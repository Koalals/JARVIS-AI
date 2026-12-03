"""Verify optional game-menu dependencies in the existing Windows venv."""
import sys
import pythoncom
import win32api
import win32gui
import mss
import cv2
from PIL import Image
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import SoftwareBitmap
from winrt.windows.storage.streams import DataWriter

if __name__ == '__main__':
    pythoncom.CoInitialize()
    try:
        engine = OcrEngine.try_create_from_language(Language('ru-RU'))
        if engine is None:
            print('Russian OCR is not installed. Add Russian in Windows Settings > Time & language > Language & region. Install basic typing / OCR support if available, then retry.')
            sys.exit(1)
        print('Russian Windows OCR is available.')
        print('Python:', sys.version.split()[0])
    finally:
        pythoncom.CoUninitialize()
