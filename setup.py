"""Opt in to a platform wheel only on builders with a C compiler."""
import os
import sys

from setuptools import Extension, setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools.command.build_ext import build_ext


class OpticsLibrary(build_ext):
    def get_ext_filename(self, fullname):
        suffix = ".dll" if sys.platform == "win32" else ".so"
        return os.path.join(*fullname.split(".")) + suffix

    def get_export_symbols(self, ext):
        # MSVC needs the C exports, not a Python module initializer.
        return ["pb_tca_v1", "pb_boxes_v1", "pb_fractional_v1"]


class PlatformWheel(bdist_wheel):
    def get_tag(self):
        # The library only uses C types. It does not link against the Python ABI.
        return "py3", "none", super().get_tag()[2]


if os.environ.get("PHYSBOOTH_BUILD_NATIVE") == "1":
    windows = sys.platform == "win32"
    setup(
        ext_modules=[Extension(
            "physbooth._engine._optics", ["src/physbooth/_engine/optics.c"],
            libraries=[] if windows else ["m"],
            extra_compile_args=(["/O2", "/fp:strict"] if windows else
                                ["-O3", "-fno-fast-math", "-ffp-contract=off"]),
        )],
        cmdclass={"build_ext": OpticsLibrary, "bdist_wheel": PlatformWheel},
    )
else:
    setup()
