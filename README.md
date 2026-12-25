# 🚀 Karachi Dual-Mode Lead Generation & Smart Client Outreach

100% free, automated lead generation & personalized outreach system built for **Abdul Rehman** (freelance web developer in Karachi, Pakistan).

## How Dual-Mode Works
- **Mode A — 24/7 Cloud Mode (GitHub Actions):** Runs automatically every day inside Karachi active business hours even when your laptop/phone is off.
  - Finds **5 new Karachi businesses** with **NO website listed** and real Google reviews (Dental Clinic, Gym, Cafe/Restaurant, Beauty Salon/Spa, Real Estate Agency).
  - Writes natural, human **Karachi Hinglish** 2-part messages + a **3-line Auto Mini-Demo Concept** using Gemini (`gemini-3.5-flash-lite`).
  - Automatically emails email-only leads via Gmail SMTP.
  - Emails you a clean **1-Tap WhatsApp Dispatch Digest** with clickable `wa.me` buttons for Msg 1 & Msg 2, plus **Pending Follow-Ups Today (+3 Days)**.
  - Auto-commits `leads.db` back to GitHub so no business is ever contacted twice.
- **Mode B — Local Wireless ADB Mode (Home Wi-Fi):** Sends 2-part WhatsApp messages hands-free (Msg 1 → 5–8s human pause → Msg 2) over Wi-Fi without any USB cable. If unreachable or locked, gracefully falls back to emailing clickable `wa.me` links.

## Strict Karachi Working Hours (PKT / UTC+5)
- **Slot 1:** 11:30 AM – 2:00 PM PKT (`06:35 AM UTC` in GitHub Actions)
- **Slot 2:** 5:00 PM – 8:30 PM PKT (`12:05 PM UTC` in GitHub Actions)

## Quick Commands (Windows)
```powershell
python main.py --test-ai              # Test 2-part Hinglish pitch + 3-line demo concept
python main.py --test-email           # Test Gmail SMTP alert
python main.py --test-adb             # Test USB or Wireless ADB + phone notification
python main.py --dry-run --limit 1    # Safe test run (no real messages sent)
python main.py --mode local           # Local run (Wireless/USB ADB -> Gmail fallback)
python main.py --mode cloud           # Cloud digest run (1-tap wa.me links in Gmail)
python main.py --force                # Bypass PKT business hours guard (for testing)
```

## One-Time Android Wireless Debugging Setup (No USB Cable!)
1. Phone and laptop **same Wi-Fi** par connect karein.
2. Phone: **Settings → Developer Options → Wireless debugging → ON**.
3. Tap **Pair device with pairing code** (aapko ek `IP:PAIR_PORT` aur 6-digit code milega).
4. Laptop terminal mein chalayein:
   ```powershell
   python main.py --pair 192.168.1.45:41234 123456
   ```
5. Phir Wireless debugging main screen wala **`IP:PORT`** copy karke `.env` mein `ADB_WIRELESS_TARGET=` ke aage daal dein (ya test karein):
   ```powershell
   python main.py --connect 192.168.1.45:37123
   python main.py --test-adb
   ```

## GitHub Actions 24/7 Cloud Setup (Free)
1. Create a **Private** repository on GitHub (e.g., `karachi-lead-outreach`) and upload this folder (make sure `.env` is NOT uploaded!).
2. Go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `GEMINI_API_KEY`
   - `GMAIL_ADDRESS`
   - `GMAIL_APP_PASSWORD`
   - `MY_NAME` (`Abdul Rehman`)
3. Open **Actions** tab → enable workflows → click **Run workflow** anytime to test!
