"""Pemeriksaan singkat setelah instalasi."""
import mesin
mesin._dll_cuda()
import ctranslate2, faster_whisper  # noqa: F401
from pathlib import Path
import cv2
cv2.FaceDetectorYN.create(str(Path(__file__).parent / "model" / "face_detection_yunet_2023mar.onnx"), "", (320, 320))
print("FFmpeg     :", mesin.ffmpeg())
print("Ekspor     :", "GPU NVIDIA" if "nvenc" in mesin.encoder()[1] else "CPU")
n = ctranslate2.get_cuda_device_count()
print("Transkrip  :", "GPU NVIDIA" if n else "CPU")
