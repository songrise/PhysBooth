"""Private Blender entry point. One inherited socket, no code or path submissions."""

import json
from contextlib import nullcontext
from pathlib import Path
import socket
import sys
import traceback
import uuid

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bpy
from physbooth.catalog import SceneError
from physbooth.errors import RequestError
from physbooth.permissions import check_mode
from physbooth.profiling import profile_request, span
from physbooth.rendering import render_capture
from physbooth.tasks import Task
from physbooth._engine.task_runtime import TaskRuntime
from physbooth.protocol import VERSION, encode, receive, validate
from physbooth._engine import camera_exposure, lighting_placement
from physbooth._engine.camera_transaction import CameraUndo, SETTING_ACTIONS
from physbooth._engine.manager import Manager, usable_camera
from physbooth._engine.execution_contract import camera_action_segments
from physbooth._engine.photographer_api import PhotographerAPI


def pick(value, fields):
    return {
        key: value[key]
        for key in fields.split()
        if key in value
        and (value[key] is None or isinstance(value[key], (int, float, bool, str)))
    }


def receipt(action, value):
    result = {"action": action}
    if isinstance(value, dict):
        if action.startswith("camera_meter_"):
            result.update(
                pick(
                    value,
                    "ev100 luminance exposure_ev metering_mode AEL_enabled skipped reason",
                )
            )
        if action == "set_subject_gaze_to_camera":
            result.update(pick(value["eye_gaze"], "applied reason"))
        if action in ("focus_uv", "set_focus_distance"):
            result.update(pick(value, "applied reason focus_limited"))
        if action == "set_pose":
            result.update(pick(value, "applied"))
    return result


def readout(data):
    """Positive allowlist. No Blender objects, full meter references or paths."""
    state = data["camera_state"]
    result = pick(
        state,
        "camera_mode iso f_stop shutter_seconds exposure_compensation_ev "
        "meter_deviation_ev ael_enabled ael_active metering_method focal_length_mm equivalent_focal_length_mm "
        "focus_mode focus_distance profile motion_blur_enabled lens_profile nd_stops diffusion_filter",
    )
    if state.get("focus_limited"):
        # Keep the actual focus stop in host metadata only.
        result["focus_limited"] = True
        result["focus_distance"] = None
    if state.get("white_balance"):
        result["white_balance"] = pick(state["white_balance"], "mode kelvin fallback")
    if state.get("diffusion_filter"):
        result["diffusion_filter"] = pick(state["diffusion_filter"], "kind strength")
    overlay = state.get("meter_overlay") or {}
    if state.get("metering_method") == "spot" and overlay.get("visible"):
        result["meter_overlay"] = dict(visible=True, uv_point=overlay["uv_point"])
    sweep = state.get("focal_length_exposure_mm")
    if isinstance(sweep, (list, tuple)):
        result["focal_length_exposure_mm"] = sweep
    result["flash"] = pick(
        data.get("camera_flash", {}),
        "enabled fired sync output_level ttl_enabled effective_energy_j",
    )
    if data.get("flash_metering"):
        result["flash_metering"] = pick(
            data["flash_metering"],
            "available ttl_applied "
            "ambient_deviation_ev total_deviation_ev effective_output_level manual_output_level",
        )
    if data.get("exposure_motion"):
        motion = data["exposure_motion"]
        result["exposure_motion"] = pick(motion, "backend shutter_seconds")
        result["exposure_motion"].update(
            pick(
                motion.get("state", {}),
                "enabled zoom_delta_mm pan_delta_deg tilt_delta_deg roll_delta_deg",
            )
        )
    return result


class Session:
    def __init__(self):
        self.folder = Path.cwd()
        self.config = json.loads((self.folder / "session.json").read_text())
        self.snapshots = {}
        self.fatal = False
        self.rolled_back = False

    @span("scene.bind")
    def bind(self, fresh):
        self.manager = Manager(self.config, fresh=fresh)
        self.api = PhotographerAPI(self.manager)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.context.preferences.filepaths.use_auto_save_temporary_files = False

    @span("state.save")
    def save(self, path, *, internal=False):
        if (
            path.parent != self.folder
            or path.is_symlink()
            or path.name in {"input.blend", "subject.blend"}
        ):
            raise ValueError("Invalid internal destination")
        if not internal:
            self.manager.scene_manager.buffers.clear()
        result = bpy.ops.wm.save_as_mainfile(
            filepath=str(path),
            copy=True,
            check_existing=False,
            compress=False,
            relative_remap=False,
        )
        if "FINISHED" not in result or not path.is_file():
            raise RuntimeError("Could not save session state")

    @span("state.load")
    def load(self, path, *, cleanup=None):
        self.fatal = True
        self.manager.scene_manager.buffers.clear()
        if "FINISHED" not in bpy.ops.wm.open_mainfile(
            filepath=str(path), use_scripts=False
        ):
            raise RuntimeError("Could not restore state")
        if cleanup is not None:
            cleanup(bpy.context.scene)
        self.bind(False)
        self.fatal = False

    @span("capture")
    def capture(self, final=False):
        before = self.runtime.state()
        self.api._apply_auto_focus()
        name = "photo.png" if final else "view.png"
        path = self.folder / name
        manager = self.manager.scene_manager
        count = self.config["final_samples" if final else "samples"]
        preset = self.config["final_preset" if final else "preview_preset"]
        render_capture(manager, str(path), name=preset, samples=count)
        data = json.loads(Path(str(path) + ".capture.json").read_text())
        self.manager.camera_wrapper.sync()
        self.runtime.verify(before)
        return dict(image=name, camera=self.runtime.obs.camera(readout(data)))

    def prepare(self, record, before, *, setup=False):
        name = record["action"]
        args = self.runtime.normalize(record, setup=setup)
        check_mode(name, before["exposure.mode"], self.runtime.task, self.runtime.kit)
        return args

    def action(self, name, args, before, index):
        if name == "set_pose":
            value = self.manager.actor.set_pose(
                args["pose"], ground=self.runtime.task.allows("actor.placement")
            )
            if "contact" in value:
                self.contacts.append(value["contact"])
            self.manager._update_smpl_joint_cache()
        else:
            value = getattr(self.api, name)(**args)
            if name == "apply_lighting_preset":
                self.runtime.reconcile_preset(args["preset"])
        result = receipt(name, value)
        if name in lighting_placement.ACTIONS:
            placements = []
            try:
                lighting_placement.resolve(self.manager, name, args, before, placements)
            finally:
                self.light_placements.extend(
                    dict(action_index=index, action=name, **item) for item in placements
                )
            if any(item["placement_limited"] for item in placements):
                result["placement_limited"] = True
        return result

    def run_actions(self, actions, *, setup=False, first=None):
        if first is None:
            validate(actions)
        results = []
        for batch, group in camera_action_segments(actions):
            before = first[0] if first is not None and not results else self.runtime.state()
            with self.api._camera_action_batch() if batch else nullcontext():
                for record in group:
                    index = len(results)
                    try:
                        with span("action." + record["action"]):
                            camera = self.manager.camera_wrapper
                            camera.last_movement = None
                            args = (first[1] if first is not None and index == 0
                                    else self.prepare(record, before, setup=setup))
                            result = self.action(record["action"], args, before, index)
                            movement = camera.last_movement
                            if movement is not None:
                                self.camera_movements.append(dict(
                                    action_index=index, action=record["action"], **movement
                                ))
                                if movement["movement_limited"]:
                                    result["movement_limited"] = True
                            results.append(result)
                        before = self.runtime.verify(before, travel=not setup)
                    except RequestError as exc:
                        exc.action_index = index
                        exc.details.setdefault("action", record["action"])
                        raise
            if batch:
                self.runtime.verify(before)
        return self.runtime.obs.receipts(results)

    def capabilities(self):
        ctx = self.runtime.context()
        camera = dict(self.runtime.kit["camera"])
        camera["modes"] = self.runtime.task.modes(camera["modes"])
        return dict(
            blender=bpy.app.version_string,
            device=self.runtime.scene.cycles.device,
            camera=camera,
            actor=ctx[3],
            joints=ctx[4],
            task=self.runtime.task.name,
            permissions=self.runtime.task.fields,
            devices=self.runtime.kit["devices"],
        )

    def dispatch(self, request):
        self.rolled_back = False
        camera_exposure.start_trace(None, enabled=False)
        self.contacts = []
        self.camera_movements = []
        self.light_placements = []
        op = request["op"]
        if op in ("initialize", "inspect_scene"):
            self.bind(True)
            if op == "inspect_scene":
                return {
                    "result": sorted(
                        o.name for o in bpy.context.scene.objects if usable_camera(o)
                    )
                }
            self.runtime = TaskRuntime(self)
            try:
                self.runtime.initialize()
            except RequestError as exc:
                raise SceneError(
                    "INVALID_INITIAL_STATE", f"initial_state[{exc.action_index}] {exc}"
                ) from exc
            except (ValueError, TypeError) as exc:
                raise SceneError(
                    "INVALID_INITIAL_STATE", "Check task, equipment and initial actions"
                ) from exc
            return {"result": self.capabilities()}
        rt = self.runtime
        if op == "staging_views":
            pose_spec = rt.tools().get("set_pose")
            if (
                not self.config["allow_staging_views"]
                or not pose_spec
                or "smplx" not in pose_spec["properties"]["pose"]["properties"]
            ):
                raise ValueError("Staging unavailable")
            from physbooth._engine.staging_views import prepare

            snapshot = self.folder / "staging.blend"
            self.save(snapshot)
            try:
                return {"result": prepare(self, request["views"], request["target_uv"])}
            finally:
                self.load(snapshot)
                snapshot.unlink(missing_ok=True)
        if op == "schemas":
            return {"result": rt.tools()}
        if op == "status":
            return {
                "result": dict(
                    usage=rt.usage, task_usage=rt.task_usage(), deployed=rt.deployed()
                )
            }
        if op == "save":
            rt.record_usage(checkpoints=1)
            handle = uuid.uuid4().hex
            path = self.folder / (handle + ".blend")
            self.save(path)
            self.snapshots[handle] = (path, rt.generation)
            return {"result": handle}
        if op in ("release", "restore"):
            handle = request["handle"]
            if handle not in self.snapshots:
                raise ValueError("Unknown or expired checkpoint")
            path, generation = self.snapshots[handle]
            if op == "release":
                path.unlink()
                del self.snapshots[handle]
                rt.record_usage(checkpoints=-1)
            else:
                if generation != rt.generation:
                    raise RequestError(
                        "Use a checkpoint saved during the current task.",
                        code="CHECKPOINT_TASK_MISMATCH", operation=op, parameter="handle",
                    )
                self.load(path)
            return {"result": True}
        if op in ("observe", "shoot"):
            rt.record_usage(captures=1)
            try:
                return self.capture(final=op == "shoot")
            except Exception:
                # Do not leave a partially updated standalone capture accessible.
                self.fatal = True
                raise
        if op not in ("apply", "step", "set_task"):
            raise ValueError("Unsupported operation")
        if op == "set_task":
            task = Task.parse(request["task"])
            actions = []
        else:
            actions = request["actions"]
            validate(actions)
            rt.record_usage(
                steps=int(bool(actions)),
                captures=int(op == "step"),
                metering_queries=sum(
                    a["action"].startswith("camera_meter_") for a in actions
                ),
            )
            if not actions:
                return self.capture() if op == "step" else {"result": []}
        # Only the first action can be checked against the initial state.
        # A previous action may change mode, placement or device availability.
        first = None
        if actions:
            before = rt.state()
            try:
                first = (before, self.prepare(actions[0], before))
            except Exception as exc:
                if isinstance(exc, RequestError):
                    exc.action_index = 0
                    exc.details.setdefault("action", actions[0]["action"])
                # Nothing mutated. Keep the same atomic failure receipt for Replay.
                self.rolled_back = True
                raise
        rollback = self.folder / "rollback.blend"
        undo = None
        if op == "apply" and all(a["action"] in SETTING_ACTIONS for a in actions):
            with span("state.camera_snapshot"):
                undo = CameraUndo(self.api)
        else:
            cleanup = self.manager.scene_manager.buffers.rollback_cleanup()
            self.save(rollback, internal=True)
        old_task, old_generation, old_start = rt.task, rt.generation, rt.start
        try:
            if op == "set_task":
                rt.activate(task)
                return {"result": self.capabilities()}
            results = self.run_actions(actions, first=first)
            if op == "step":
                return dict(**self.capture(), results=results)
            return {"result": results}
        except Exception:
            rt.task, rt.generation, rt.start = old_task, old_generation, old_start
            if undo is None:
                self.load(rollback, cleanup=cleanup)
            else:
                self.fatal = True
                with span("state.camera_restore"):
                    undo.restore()
                self.fatal = False
            self.rolled_back = True
            raise

    def transaction(self, request):
        # Counters persist across scene restores. Failed batches leave them unchanged.
        rt = getattr(self, "runtime", None)
        usage = rt.usage.copy() if rt else None
        try:
            reply = self.dispatch(request)
            if self.contacts:
                reply["contacts"] = self.contacts
            if self.camera_movements:
                reply["camera_movements"] = self.camera_movements
            if self.light_placements:
                reply["light_placements"] = self.light_placements
            return reply
        except Exception:
            if rt:
                rt.usage = usage
            raise


def main():
    with socket.socket(fileno=int(sys.argv[-1])) as conn, conn.makefile("rb") as stream:
        session = Session()
        while True:
            try:
                request = receive(stream)
            except ConnectionError:
                break
            response = dict(seq=request["seq"], version=VERSION)
            try:
                if request["version"] != VERSION:
                    raise ValueError("Protocol version mismatch")
                with profile_request(
                    response,
                    session.config.get("profiling")
                    and request["op"] not in ("schemas", "status"),
                ):
                    reply = session.transaction(request)
                if request["op"] not in ("schemas", "status", "inspect_scene"):
                    reply["usage"] = session.runtime.usage
                    if session.config.get("diagnostics"):
                        try:
                            camera_exposure.export_trace(
                                session.folder / "exposure.json"
                            )
                        except Exception:
                            traceback.print_exc()
                            reply["trace_error"] = True
                packet = encode(dict(**response, ok=True, **reply))
            except Exception as exc:
                traceback.print_exc()
                error = (
                    "INVALID_ACTION"
                    if isinstance(exc, (ValueError, TypeError))
                    else "EXECUTION_FAILED"
                )
                if isinstance(exc, RequestError):
                    error = exc.code
                    response.update(action_index=exc.action_index, diagnostic=str(exc),
                                    details=exc.details)
                if isinstance(exc, lighting_placement.PlacementBlocked):
                    error = "LIGHT_PLACEMENT_BLOCKED"
                    response["light_placements"] = session.light_placements
                if request["op"] in ("initialize", "inspect_scene"):
                    if isinstance(exc, SceneError):
                        error = exc.code
                        response["diagnostic"] = str(exc)
                        if isinstance(exc.__cause__, RequestError):
                            cause = exc.__cause__
                            response.update(
                                action_index=cause.action_index,
                                details=dict(cause.details, reason_code=cause.code),
                            )
                    else:
                        error = "SCENE_LOAD_FAILED"
                        response["diagnostic"] = (
                            "Could not initialize scene. Check Blender's worker log."
                        )
                packet = encode(
                    dict(
                        **response,
                        ok=False,
                        error=error,
                        rolled_back=session.rolled_back,
                        fatal=session.fatal,
                    )
                )
            conn.sendall(packet)
            if session.fatal:
                break


if __name__ == "__main__":
    main()
