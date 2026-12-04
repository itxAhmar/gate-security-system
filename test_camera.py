# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
test_camera.py — check a camera URL BEFORE running the full app.
Only needs opencv; doesn't touch the database or the rest of the project.

Usage examples:
    python test_camera.py "rtsp://admin:pass123@192.168.1.20:554/stream1"
    python test_camera.py "http://192.168.1.20:8080/video"
    python test_camera.py "C:\\Videos\\gate_test.mp4"
"""
import sys
import cv2


def main():
    if len(sys.argv) < 2:
        print('Usage: python test_camera.py "<rtsp-or-http-url-or-file-path>"')
        sys.exit(1)

    src = sys.argv[1]
    print(f"Trying to open: {src}")
    cap = cv2.VideoCapture(src, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        print("\nFAILED to open this source.\nChecklist:")
        print("  - Is the camera powered on and on the same network as this PC?")
        print("  - Is the username/password/port/path in the URL correct?")
        print("  - Try the exact same URL in VLC (Media > Open Network Stream) first —")
        print("    if VLC can't open it either, the problem is the camera/network, not this app.")
        sys.exit(1)

    ok, frame = cap.read()
    if not ok:
        print("\nOpened the connection but could not read a frame. Same checklist as above.")
        sys.exit(1)

    print(f"\nSUCCESS — read a frame of size {frame.shape[1]}x{frame.shape[0]}")
    out_path = "camera_test_snapshot.jpg"
    cv2.imwrite(out_path, frame)
    print(f"Saved a snapshot to {out_path} — open it to confirm it's really your camera's view.")
    cap.release()


if __name__ == "__main__":
    main()
