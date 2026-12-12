# FieldPulse mobile app (Flutter, Android first)

Offline-first: everything is saved on the phone (SQLite outbox) and uploaded when there is signal.
Every record has a client_id made on the phone, so uploading again never makes duplicates.

## Screens
- Login (server address under "Server"; rep is locked to one phone)
- Home: check in / check out status, sync button with "waiting" count
- Attendance: front-camera selfie (~150 KB JPEG) + GPS + time; fake-GPS is flagged
- Visit: choose customer, check in (GPS), purpose, discussion, products detailed, next action, check out (GPS)
- Order: customer, items + qty, price guide from ERPNext price list, notes; goes to ERPNext as a DRAFT
- New lead, My orders (status from ERPNext)

## Run on a phone or emulator
1. Install Flutter 3.50 + Android Studio (Android SDK).
2. Start the backend (see ../README.md). Emulator reaches the PC at http://10.0.2.2:8000 (default).
   A real phone on the same Wi-Fi: use http://<PC IP>:8000 in "Server".
3. `flutter pub get` then `flutter run`, or `flutter build apk --release` for an APK.

## Tests
- `flutter test` - outbox/sync logic with a fake server
- `FP_API=http://localhost:8000 FP_USER=ali FP_PASS=... flutter test test/end_to_end_test.dart`
  full offline day against the real backend + local ERPNext

## Before the pilot
- Remove `android:usesCleartextTraffic="true"` (only for local http testing); production uses https://fieldpulse.prixpharma.info
- App signing key, app icon, Urdu labels if wanted
