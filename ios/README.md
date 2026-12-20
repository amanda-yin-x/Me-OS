# Me-OS on iPhone

The native client is a SwiftUI app for iPhone running iOS 17 or newer. The Xcode project uses Apple frameworks and the existing FastAPI server. You can also install the website from Safari. Both clients use the same single workspace account as the Mac browser.

## What you can use

| Client | How to open it | What it needs |
| --- | --- | --- |
| Website | Open the workspace in a browser | A reachable Mac server and the workspace login |
| Home Screen web app | Add Today from Safari | Private HTTPS, Safari, and the same login |
| SwiftUI iPhone app | Build and sign the MeOS target in Xcode | An Apple Account for signing, a compatible iPhone, and the workspace login |

The website and native app use the Mac's SQLite database and file archive through the same API. This setup adds no paid database, cloud model, telemetry service, or storage account. Storage capacity depends on the Mac. New records become visible to other clients when they refresh. Time selection is a device-local preference. Keep the Mac awake for live access. Existing iCloud Shortcuts provide a separate capture path and use your iCloud storage allowance.

The SwiftUI client has native Today, Library and Projects tabs. Capture accepts bilingual text, a URL and an optional file from Files. You can inspect originals and source paragraphs, correct a note, link a source to a project, continue conversations and inspect citations. Projects supports priorities, actions, outcomes and selected-record drafts. Export prepares Markdown for manual review. Settings lets you edit your profile and remove the stored login. The website retains complete administration, backup instructions, job history, opportunity editing and Karakeep import. The native target currently has no Share Sheet extension or offline queue.

## Get the private address first

1. Start the existing workspace on the Mac if necessary. Follow the [Mac setup](../README.md#start-on-your-mac). Check the login in a Mac browser.
2. Follow [private Safari access](../docs/PHONE_SETUP.md#private-safari-access) to connect both devices to your own private network. Use the HTTPS address reported by Tailscale Serve. Limit access to your devices.
3. Load that address on iPhone while the Mac is awake. The phone's loopback address refers to the phone itself. Keep the workspace login enabled.
4. Use the workspace username and local password configured on the Mac. Apple credentials are used for development signing only. Tailscale controls the network route. Neither service supplies the workspace password.

## Install from Safari

1. Open Today using the private HTTPS address in Safari.
2. Tap Share, choose **Add to Home Screen**, enable **Open as Web App** if shown, then tap **Add**. Some Safari layouts put Share under More. See [Apple’s instructions](https://support.apple.com/guide/iphone/open-as-web-app-iphea86e5236/27/ios/27).
3. Launch the sunset icon. Sign in again if prompted. Check that your projects appear. The web app uses the live server and does not cache a private library for offline use.

## Install the separate native app

1. On your Mac, install a full version of Xcode compatible with both macOS and the connected phone. Check [Apple’s Xcode compatibility table](https://developer.apple.com/xcode/system-requirements). macOS 15.7.3 was present during this review. Xcode 26.3 is one option for that Mac version if it supports your phone. A newer phone may require a newer macOS and Xcode. Ensure you have enough free disk space for Xcode and iOS support files first.
2. Open Xcode once to complete setup, accept its terms, and install the iOS platform components. In **Xcode → Settings → Accounts** (or **Apple Accounts**), sign in to your Apple Account. No Apple password belongs in this project.
3. From the repository root, run `open ios/MeOS.xcodeproj`. Select the blue project, then **Targets → MeOS → Signing & Capabilities**. Leave automatic signing enabled. Select your **Personal Team** and replace the placeholder `org.example.MeOS` with an available unique bundle identifier. Keep local signing changes private. No team, certificate or provisioning profile is supplied.
4. Connect and unlock the iPhone, approve trust prompts and choose the phone as the run destination. Enable Developer Mode on the phone if requested, including the restart and confirmation. See [running on a physical device](https://developer.apple.com/documentation/xcode/running-your-app-on-simulated-or-physical-devices).
5. Choose the **MeOS** scheme and press **⌘R**. Accept any device developer-trust prompt for your own signing identity. If Xcode reports a signing error, check the selected team, unique identifier, phone pairing and supported OS versions.
6. In Me-OS, enter the **private HTTPS origin** without a path, query or credentials in the address. Enter the same workspace username and password as the web version, then tap **Connect**. The app checks the server before saving credentials to the device-only Keychain. Use Settings → **Sign out on this device** to clear them or switch servers.
7. A free Personal Team requires periodic reinstallation. Apple currently documents a seven-day provisioning period. After it expires, rerun the same target from Xcode with the same team and identifier. Review [Apple’s free account limits](https://developer.apple.com/help/account/basics/about-your-developer-account). No App Store submission or paid membership was initiated.

## Verify the device

- [ ] Launch from a cold start, sign in, quit and relaunch. Confirm Keychain restoration, sign out and confirm the login screen returns.
- [ ] Capture a clearly labeled test note containing a newline, Chinese text, a number and a negative. Add a file from Files. Check the original text and bytes in the Mac browser, edit the additional note and refresh Library on the phone.
- [ ] Open a project and accept one small action. Verify the same action leads Today on both devices. Change the duration without editing the action.
- [ ] Send a source question, open the cited paragraph, then type another question while polling runs. Confirm your unsent text survives. Check VoiceOver, large Dynamic Type, keyboard and safe areas.
- [ ] Export a selected-only draft. Check that no unrelated material appears. Open an attachment in Quick Look.
- [ ] Try Wi-Fi, cellular, an unreachable Mac and a retry. Confirm the native app keeps the draft in the open form and reports connection failures. Keep a separate copy before dismissing a form or closing the app.

## Technical verification

The Xcode project includes ten Swift source files, an asset catalog and a shared scheme. The Mac command-line check uses the shared SwiftUI and networking code, a temporary account, a fresh database and a local loopback test server. It never loads the app's Keychain account. The Debug-only HTTP exception is limited to numeric loopback. Release connections require HTTPS. The client rejects redirects and uses an ephemeral URL session with no shared cookie or credential storage.

Run from the project root on a Mac with Swift and the workspace Python environment installed.

```sh
.venv/bin/python scripts/check_swift_client.py
plutil -lint ios/MeOS.xcodeproj/project.pbxproj
```

With full Xcode and iOS platform support, test the simulator build before signing.

```sh
xcodebuild -project ios/MeOS.xcodeproj -scheme MeOS -configuration Debug \
  -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
```

The macOS compilation and isolated API checks passed during development. The iOS SDK build, Simulator UI, signing, physical installation, iOS Keychain and Quick Look checks remain open. WebKit phone-sized screenshots are browser evidence only.
