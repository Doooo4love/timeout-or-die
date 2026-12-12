import requests
import subprocess

# all three of these can hang forever
requests.get("https://example.com/status")
requests.post("https://example.com/hook", timeout=None)
subprocess.run(["ffmpeg", "-i", "in.mp4", "out.mp4"])

# this one is fine
requests.get("https://example.com/status", timeout=5)
