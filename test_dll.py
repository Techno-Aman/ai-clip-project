import os
from pathlib import Path
import ctypes
import nvidia

nvidia_path = Path(nvidia.__path__[0])

dll_directories = [
    nvidia_path / "cublas" / "bin",
    nvidia_path / "cudnn" / "bin",
]

# Register DLL directories
dll_handles = []

for directory in dll_directories:
    print("Registering:", directory)
    dll_handles.append(os.add_dll_directory(str(directory)))

# Try loading cuBLAS directly
dll_path = nvidia_path / "cublas" / "bin" / "cublas64_12.dll"

print("\nTesting:", dll_path)

try:
    dll = ctypes.WinDLL(str(dll_path))
    print("SUCCESS: cuBLAS loaded!")
except OSError as e:
    print("FAILED to load cuBLAS:")
    print(e)