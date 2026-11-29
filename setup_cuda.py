import os
from pathlib import Path
import nvidia


nvidia_path = Path(nvidia.__path__[0])

cublas_bin = nvidia_path / "cublas" / "bin"
cudnn_bin = nvidia_path / "cudnn" / "bin"

print("cuBLAS directory:", cublas_bin)
print("cuDNN directory:", cudnn_bin)

# Register CUDA DLL directories
os.add_dll_directory(str(cublas_bin))
os.add_dll_directory(str(cudnn_bin))

print("CUDA DLL directories registered successfully!")

# Verify that the DLLs actually exist
print("cuBLAS DLL exists:", (cublas_bin / "cublas64_12.dll").exists())
print("cuDNN DLL exists:", (cudnn_bin / "cudnn64_9.dll").exists())