import os
import json
import asyncio
import subprocess
import requests
import edge_tts
import google.generativeai as genai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# =========================
# 環境変数（GitHub Secrets）
# =========================
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
YOUTUBE_REFRESH_TOKEN = os.environ["YOUTUBE_REFRESH_TOKEN"]
YOUTUBE_CLIENT_ID = os.environ["YOUTUBE_CLIENT_ID"]
YOUTUBE_CLIENT_SECRET = os.environ["YOUTUBE_CLIENT_SECRET"]
PEXELS_API_KEY = os.environ["PEXELS_API_KEY"]

# =========================
# 1. 台本生成 (Gemini)
# =========================
def generate_script():
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel("gemini-1.5-flash")
    prompt = """
あなたはYouTubeショートの構成作家です。
以下の条件で1本分の台本を書いてください。
- 縦型ショート（20〜30秒）
- 冒頭1文でフック（興味を引く）
- 本体3文で内容
- 最後にオチ1文
- テーマ：テストの珍回答、日常の小ネタ、選択ゲームのどれか
- 既存の動画の内容はパクらず、新しいものにする
- 出力は本文のみ。タイトルや注釈は不要。
"""
    res = model.generate_content(prompt)
    return res.text.strip()

# =========================
# 2. 音声生成 (edge-tts)
# =========================
async def generate_voice(text, out_path):
    communicate = edge_tts.Communicate(text, "ja-JP-NanamiNeural")
    await communicate.save(out_path)

# =========================
# 3. 背景動画取得 (Pexels)
# =========================
def fetch_background_video(out_path):
    headers = {"Authorization": PEXELS_API_KEY}
    res = requests.get(
        "https://api.pexels.com/videos/search?query=abstract&per_page=1&orientation=portrait",
        headers=headers,
        timeout=30,
    )
    res.raise_for_status()
    data = res.json()
    videos = data.get("videos", [])
    if not videos:
        raise RuntimeError("Pexels returned no videos")
    # 一番小さいファイルを選ぶ
    files = sorted(videos[0]["video_files"], key=lambda x: x.get("width", 9999))
    url = files[0]["link"]
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    with open(out_path, "wb") as f:
        f.write(r.content)

# =========================
# 4. 動画結合 (ffmpeg)
# =========================
def make_video(bg_path, voice_path, out_path):
    cmd = [
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", bg_path,
        "-i", voice_path,
        "-shortest",
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
        "-c:a", "aac", "-b:a", "128k",
        "-pix_fmt", "yuv420p",
        out_path,
    ]
    subprocess.run(cmd, check=True)

# =========================
# 5. YouTube投稿
# =========================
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

# =========================
# メイン
# =========================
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
    make_video(bg_path, voice_path, out_path)

    title = script.splitlines()[0][:80]
    video_id = upload_youtube(out_path, title, script)
    print("投稿完了: https://youtu.be/" + video_id)

if __name__ == "__main__":
    main()
