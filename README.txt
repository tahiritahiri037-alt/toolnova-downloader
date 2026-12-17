BACKEND API - LAGANE KA TAREEQA (Roman Urdu)
============================================

Ye backend Blogspot wale design ko asal download ki taqat deta hai.
Blogspot par ye nahi chalega; isay kisi server par lagana hoga.

FILES
-----
app.py            Asal API code (Python, sirf yt-dlp chahiye)
requirements.txt  Zaroori package ki list
Dockerfile        Render / Railway / VPS par asani se lagane ke liye

OPTION 1: RENDER.COM (asaan, free plan se shuru)
------------------------------------------------
1. render.com par account banayein, "New > Web Service" select karein.
2. Is backend folder ko GitHub par upload karke Render se connect karein,
   ya Docker wala option chunein (Dockerfile khud chal jayega).
3. Environment variables mein ye likhein:
     SECRET_KEY       = koi lambi random key (masalan 40+ characters)
     ALLOWED_ORIGINS  = https://aapki-site.blogspot.com
4. Deploy karein. Render aap ko ek address dega, masalan:
     https://mera-downloader.onrender.com
5. Browser mein woh address khol kar check karein:
     "Downloader API chal rahi hai" nazar aana chahiye.
6. Blogspot wale code mein API_URL is tarah likhein:
     var API_URL = "https://mera-downloader.onrender.com/download";

OPTION 2: APNA VPS / COMPUTER
-----------------------------
1. Python 3.10+ aur ffmpeg install karein.
2. pip install -r requirements.txt
3. SECRET_KEY=... ALLOWED_ORIGINS=https://aapki-site.blogspot.com python app.py
4. Website ko HTTPS par rakhein, warna Blogspot (HTTPS) API ko block kar dega.

ZAROORI BAATEIN
---------------
- Free hosting par server so jata hai, pehli request slow hogi.
- Kuch platforms (khas tor par YouTube / Instagram) datacenter server ke
  IP ko block kar sakte hain, is liye har link har server par kaam kare,
  is ki guarantee nahi hai. yt-dlp ko update rakhna lazmi hai:
    pip install -U yt-dlp
- Snapchat aur Likee ka support mehdood hai; kuch links kaam nahi karenge.
- Sirf public content chalega. Private, login wali ya DRM protected
  videos download nahi hongi.
- Sirf wahi content download karne dein jis ke rights user ke paas hon.
  Copyright wala content dene se website aur server dono band ho sakte hain.
- Bari files server ki bandwidth khati hain; MAX_FILE_MB aur
  MAX_DURATION_SECONDS environment variables se limit badal sakte hain.
