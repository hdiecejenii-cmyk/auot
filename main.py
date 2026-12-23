import os
import asyncio
import subprocess
import textwrap
import requests
import edge_tts
import google.generativeai as genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
YOUTUBE_REFRESH_TOKEN = os.environ["YOUTUBE_REFRESH_TOKEN"]
YOUTUBE_CLIENT_ID = os.environ["YOUTUBE_CLIENT_ID"]
YOUTUBE_CLIENT_SECRET = os.environ["YOUTUBE_CLIENT_SECRET"]
PIXABAY_API_KEY = os.environ["PIXABAY_API_KEY"]

def generate_script():
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel("gemini-3.5-flash-lite")
    prompt = """
縦型ショート用の台本を書いて。
冒頭1文でフック。本体3文。最後にオチ1文。20秒で読める長さ。
テーマは「テストの珍回答」「日常の小ネタ」「選択ゲーム」のどれか。
既存の動画の内容はぱくらず、新しいネタにする。
本文だけ出力して。
"""
    res = model.generate_content(prompt)
    return res.text.strip()

async def generate_voice(text, out_path):
    communicate = edge_tts.Communicate(text, "ja-JP-NanamiNeural")
    await communicate.save(out_path)

def fetch_background_video(out_path):
    params = {
        "key": PIXABAY_API_KEY,
        "q": "abstract",
        "video_type": "film",
        "per_page": 3,
    }
    res = requests.get("https://pixabay.com/api/videos/", params=params, timeout=30)
    res.raise_for_status()
    data = res.json()
    hits = data.get("hits", [])
    if not hits:
        raise RuntimeError("Pixabay returned no videos")

    url = None
    for hit in hits:
        videos = hit.get("videos", {})
        for size in ["medium", "small", "large"]:
            v = videos.get(size)
            if v and v.get("url"):
                url = v["url"]
                break
        if url:
            break
    if not url:
        raise RuntimeError("Pixabay returned no usable video URL")

    r = requests.get(url, timeout=60)
    r.raise_for_status()
    with open(out_path, "wb") as f:
        f.write(r.content)

def make_video(bg_path, voice_path, out_path, text):
    wrapped = textwrap.fill(text, 16)
    wrapped = wrapped.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    wrapped = wrapped.replace("%", "\\%")

    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,"
        "drawbox=x=0:y=ih*0.65:w=iw:h=ih*0.3:color=black@0.55:t=fill,"
        "drawtext=fontfile=/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc:"
        f"text='{wrapped}':"
        "fontcolor=white:fontsize=54:"
        "x=(w-text_w)/2:y=h*0.68:"
        "line_spacing=12"
    )

    cmd = [
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", bg_path,
        "-i", voice_path,
        "-shortest",
        "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
        "-c:a", "aac", "-b:a", "128k",
        "-pix_fmt", "yuv420p",
        out_path,
    ]
    subprocess.run(cmd, check=True)

def upload_youtube(video_path, title, description):
    creds = Credentials(
        token=None,
        refresh_token=YOUTUBE_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=YOUTUBE_CLIENT_ID,
        client_secret=YOUTUBE_CLIENT_SECRET,
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )
    response = request.execute()
    return response["id"]

def main():
    script = generate_script()
    print("台本:\n", script)

    with open("script.txt", "w", encoding="utf-8") as f:
        f.write(script)

    voice_path = "voice.mp3"
    asyncio.run(generate_voice(script, voice_path))

    bg_path = "bg.mp4"
    fetch_background_video(bg_path)

    out_path = "short.mp4"
    make_video(bg_path, voice_path, out_path, script)

    title = script.splitlines()[0][:80]
    video_id = upload_youtube(out_path, title, script)
    print("投稿完了: https://youtu.be/" + video_id)

if __name__ == "__main__":
    main()
