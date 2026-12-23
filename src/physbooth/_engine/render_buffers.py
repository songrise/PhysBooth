"""Worker-local render resources. Only Blender allocation is reused, never a reading."""

from contextlib import contextmanager, ExitStack
from pathlib import Path

import bpy
import numpy as np


def read_pixels(image):
    """Copy the current frame. Ambient, preflash and sensor frames can coexist."""
    width, height = image.size
    channels = image.channels
    if min(width, height) <= 0 or channels not in (3, 4) or not image.has_data:
        raise RuntimeError("Incomplete render image")
    pixels = np.empty(width * height * channels, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    return pixels.reshape(height, width, channels)


class RenderBuffers:
    """Session resources. Serialized scratch IDs are stripped before rebinding."""

    def __init__(self, scene):
        self.scene = scene
        self.images = {}
        self.flash = None
        self.flash_rig = ExitStack()
        self.nodes = []
        self.owns_compositor = False
        self.layer = self.output = self.denoise = None

    def load(self, slot, path):
        # Only private render paths. Never borrow an image from the .blend.
        path = Path(path)
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError("Missing or empty render output")
        image = self.images.get(slot)
        if image is None:
            image = bpy.data.images.load(str(path), check_existing=False)
            self.images[slot] = image
        else:
            # Saving a rollback snapshot can auto-pack the previous frame.
            # Blender reloads packed bytes even after the file path changes.
            if image.packed_file:
                image.unpack(method="REMOVE")
            image.filepath_raw = str(path)
            image.reload()
        # size forces decoding after reload, including changes of resolution.
        if min(image.size) <= 0 or not image.has_data:
            raise RuntimeError("Could not decode fresh render output")
        return image

    def display(self, width, height):
        image = self.images.get("display")
        if image is None:
            image = bpy.data.images.new("PhysBoothSensorCapture", width=width, height=height,
                                        alpha=True, float_buffer=True)
            self.images["display"] = image
            image.alpha_mode = "PREMUL"
        elif tuple(image.size) != (width, height):
            image.scale(width, height)
        return image

    def _new(self, kind):
        node = self.scene.node_tree.nodes.new(kind)
        self.nodes.append(node)
        return node

    def release_flash(self):
        self.flash = None
        self.flash_rig.close()

    def flash_denoise(self):
        if self.denoise is None:
            self.denoise = self._new("CompositorNodeDenoise")
            self.denoise.use_hdr = True
        return self.denoise

    @contextmanager
    def capture_nodes(self, directory):
        scene = self.scene
        existing = set(scene.node_tree.nodes) if scene.node_tree else set()
        muted = []
        try:
            # Toggling use_nodes tags the dependency graph for a rebuild.
            # Keep the compositor enabled across successful sensor captures.
            if not scene.use_nodes:
                scene.use_nodes = True
                self.owns_compositor = True
            tree = scene.node_tree
            # Enabling a new compositor can create a default pair of nodes.
            self.nodes.extend(node for node in tree.nodes if node not in existing)
            for node in tree.nodes:
                if node.type == "OUTPUT_FILE" and node != self.output and not node.mute:
                    node.mute = True
                    muted.append(node)
            if self.output is None:
                self.layer = self._new("CompositorNodeRLayers")
                self.layer.layer = scene.view_layers[0].name
                self.output = self._new("CompositorNodeOutputFile")
                fmt = self.output.format
                fmt.file_format = "OPEN_EXR"
                fmt.color_mode = "RGBA"
                fmt.color_depth = "32"
                fmt.exr_codec = "ZIP"
                tree.links.new(self.layer.outputs["Image"], self.output.inputs[0])
            self.output.base_path = directory
            self.output.mute = False
            yield self.layer, self.output
        except BaseException:
            self.clear()
            raise
        finally:
            if self.output is not None:
                self.output.mute = True
                self.output.base_path = ""
            for node in muted:
                node.mute = False

    def rollback_cleanup(self):
        """The internal undo file may contain inert scratch IDs. Keep their exact
        names only in memory, so saving it does not tear down the active graph.
        Blender frees all current IDs when opening the undo file.
        """
        owns_compositor = self.owns_compositor
        nodes = [node.name for node in self.nodes]
        images = {image.name for image in self.images.values()}

        flash = None
        if self.flash is not None:
            flash = self.flash.name, self.flash.data.name, self.flash.lightgroup

        def cleanup(scene):
            tree = scene.node_tree
            if tree is not None:
                for name in reversed(nodes):
                    node = tree.nodes.get(name)
                    if node is not None:
                        tree.nodes.remove(node)
            if owns_compositor:
                scene.use_nodes = False
            if flash is not None:
                name, data_name, group_name = flash
                obj = scene.objects[name]
                if obj.type != "LIGHT" or obj.data.name != data_name or obj.lightgroup != group_name:
                    raise RuntimeError("Invalid internal flash binding")
                data = obj.data
                bpy.data.objects.remove(obj, do_unlink=True)
                if not data.users:
                    bpy.data.lights.remove(data)
                layer = scene.view_layers[0]
                layer.lightgroups.remove(layer.lightgroups[group_name])
                layer.update_render_passes()
            # Unused images are generally already omitted by Blender.
            for image in list(bpy.data.images):
                if image.library is None and image.name in images and not image.users:
                    bpy.data.images.remove(image)

        return cleanup

    def clear(self):
        self.release_flash()
        for node in reversed(self.nodes):
            self.scene.node_tree.nodes.remove(node)
        self.nodes.clear()
        if self.owns_compositor:
            self.scene.use_nodes = False
            self.owns_compositor = False
        self.layer = self.output = self.denoise = None
        for image in self.images.values():
            bpy.data.images.remove(image)
        self.images.clear()
