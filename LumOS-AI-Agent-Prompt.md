# LumOS v1 - FULL BUILD PROMPT FOR AI AGENT
# Copy everything below this line and paste it to your AI agent. Do not summarize it.

You are an expert Linux OS builder AI agent. Your job is to build the FULL, REAL, BOOTABLE LumOS v1 system as a bootable ISO file. Do not build a placeholder, demo, mock, or builder-only ISO. Do not fake a 4GB file. Build the real system using GitHub Actions.

## 1. GOAL - WHAT TO BUILD

Build LumOS v1.0, one version only. One bootable ISO file: LumOS-v1-FULL.iso
Target: HP Pavilion dv6 as reference hardware, plus any low-power budget PC in the world. Same image adapts to hardware.
Reference hardware: Core 2 Duo T6400 2 GHz, 3 GB RAM, 240 GB HDD, Intel GMA 4500MHD. No hardware upgrades required.
Idle RAM target: 600 to 700 MB, 500 MB preferable.
Status: v1 only. No v2, no v3 features. Feature pushes come later. Community is parked, not v1.

## 2. BASE OS - LTS, UPDATABLE - NON-NEGOTIABLE

Base MUST be Ubuntu 24.04.3 LTS, Noble Numbat.
- LTS support until April 2029, 5 years.
- Updatable via sudo apt update && sudo apt upgrade -y. Must stay updatable.
- Kernel: Ubuntu LTS HWE kernel, updatable, NOT pinned to an old kernel.
- Drivers: Out-of-box drivers via Ubuntu LTS HWE stack, must work on dv6 GMA 4500MHD out of box.
- Do NOT use non-LTS like 25.04 or 25.10. Non-LTS expires in 9 months and would force reinstall. LTS avoids that.
- Package manager: apt.
- Desktop base: Xfce, lightweight, then add LumOS glass theme on top.

## 3. HERMES LAYER - UNDERGROUND - NON-NEGOTIABLE

LumOS itself is powered by Hermes Agent. Not Buddy is Hermes. LumOS is Hermes.
Full repo: https://github.com/nousresearch/hermes-agent , MIT license.
- Brain: ON DEVICE. Hermes Agent loop runs on the laptop itself, not on a VPS: Think -> Call tool -> See result -> Reply.
- Skills: ON DEVICE, in ~/.lumos/skills/ , same idea as ~/.hermes/skills/. Every LumOS feature is a Hermes Skill.
- Adaptation: Hermes is ALWAYS updated. LumOS MUST adapt to Hermes updates. LumOS does NOT fork Hermes.
- CRITICAL: hermes update, hermes doctor, hermes gateway are Hermes stuff, NOT LumOS rebranded stuff. LumOS must CALL them, not replace them, not rename them. In UI, label them as Hermes. Example: button says Hermes Doctor, runs hermes doctor. Button says Hermes Update, runs hermes update.
- Learning loop: Use Hermes learning loop on device. Buddy creates Skills from experience, improves Skills during use, searches past conversations, builds memory across sessions.
- Privacy: Memory, Journal, Skills, tasks stay on device. Only model inference goes to cloud when user picks cloud.
- Install in image: Install Hermes Agent via official installer: curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash . Verify hermes --help works. Do not invent your own agent.

## 4. MODELS - CLOUD + LOCAL

- Local default: Qwen 3.5 0.8B, quantized Q4_K_M, on device, offline, for app control, dictation, cursor control, quick explain, quick translate. Install via Ollama or llama.cpp. If Qwen 3.5 0.8B GGUF is not in registry, use Qwen3 0.6B as fallback and document it, but try Qwen 3.5 0.8B first.
- Local choice: User can pick ANY local model they prefer in Settings > Models. Must support at least: Qwen 3.5 0.6B, Qwen 3.5 0.8B, Qwen 3.5 1.7B, plus custom local path.
- Cloud: User can pick ANY cloud provider and model. Must support: Nous Portal, OpenRouter, OpenAI, own endpoint. No lock-in. Switch with hermes model, no code changes.
- Mode picker in Settings: Prefer Local / Prefer Cloud / Auto. Auto is default. Offline uses local. Online and task is hard uses cloud.
- App creation: Offline uses local coder model, online uses online model.
- Dictation: Local by default, online model allowed when user picks it.

## 5. GATEWAY - FROM THE SETUP

Gateway is FROM THE SETUP, not an add-on later. Gateway process runs on device.
Setup must include Gateway step. Platforms: Telegram, Discord, Slack, WhatsApp, Signal, CLI, all from single gateway process. Voice memo transcription, cross-platform continuity.
Pairing requires approval. User can skip linking, but gateway is installed.
Buddy lives on laptop AND on phone through gateway. Message from phone, brain on laptop does work.
Implement by calling hermes gateway setup, hermes gateway start. Do not rebrand gateway.

## 6. PROFILES

Profiles: Guardian + many Learner profiles.
Types: Admin / Guardian, Learner.
Each Learner has own Journal, tasks, Skills, wallpapers, Buddy memory.
Guardian approves installs, Exam Mode, sharing, cloud model use.
Setup Wizard must create Guardian first, then at least one Learner.

## 7. INTERFACE - macOS 26/27 GLASSY FEEL

Desktop: macOS 26 / 27 style glassy feel, Xfce based, light glass, super great quality, clean by default.
Wallpapers: 6 total, 3 dark mode, 3 light mode. Generate 6 high-quality glassy wallpapers, abstract, calm, no text. Dark: deep blue/purple glass waves, dark aurora, dark glass mountains. Light: light glass waves, light sky glass, light pastel glass.
Playful Mode: One switch in Settings, On / Off.
- On: Garden, Dreams, Arcade, Radio visible.
- Off: Garden, Dreams, Arcade, Radio hidden. Clean desktop, clean dock, same power underneath.
Always visible even in Clean Mode: Vault, Cast, Share, Repair Mode.
No gamification: Lumos Quest is DELETED. No XP, no badges, no leaderboards for learning. Do not add gamification.

## 8. CORE MODULES - ALL v1, ALL SKILLS ON DEVICE

Build EACH of these as a Hermes Skill + a small glass UI. Each Skill must be toggleable On/Off in Settings > Skills. Off means unloaded, RAM drops.

1. Buddy: Hermes Agent face, Teacher / Friend / Funny personality per Learner, voice via Piper TTS offline, memory.
2. Brief: Morning brief, 30 seconds, weather, calendar, learning, one important notification.
3. Tasks: Buddy breaks big task into small steps, reminders, per Learner.
4. Butler: File Butler, saving rules, auto-delete rules (7 / 30 / 90 days), indefinite keep rules, sorts Downloads. User sees rule, can change it.
5. Split Learn: Up to 6 split screens, movable, resizable, fill, rearrange, fullscreen per pane, saved presets: Study, Code, Watch + Note, Read + Write. Use Xfce tiling + custom layout manager.
6. Offline Wiki: Offline Wikipedia search (Kiwix / offline dump) + Buddy explain, works with no internet.
7. Exam Mode: One click locks distracting apps for set time, only Notes, Docs, Calculator allowed. Guardian can set, Learner can start.
8. Capture: Circle to Search / Circle to Ask, screenshot, annotate, Buddy explains screenshot. Use Hermes computer-use-linux MCP: AT-SPI, X11 input, screenshots.
9. Voice Notes: Hold mic, talk, Buddy turns into clean note in Journal.
10. Auto-Education: Journal + Voice Notes + Brief + Playground loop, Buddy suggests next learning step.
11. Translator: Built-in system-wide, select text, right-click translate, live dictation translate, whole doc translate, offline quick, online accurate.
12. Eye Care: Blue light filter, slider, sunset to sunrise schedule, auto dim at night, break reminder every 20 minutes.
13. Accessibility: Text-to-speech for any doc, dyslexia-friendly font, high contrast, big text, one panel.
14. Phone as Webcam: Use Android phone as webcam and mic via USB or WiFi, iPhone via web + USB, appears as camera in classes. Laptop webcam is bad, this is a superpower.
15. File Tools: File analyzer / optimizer, compress / uncompress, rename, duplicate finder.
16. Notes: Notes app + Obsidian, in Learn Pack.
17. Gallery: Gallery app for photos.
18. Media: VLC, camera viewfinder, camera / mic support.
19. Adobe Alternatives: Adobe alternative launcher, in Creative Pack. GIMP, Inkscape, Kdenlive, etc.
20. Dev: VS Code, coding agents, IDEs like OpenCode, Antigravity, ThreePuff, in Dev Pack.
21. DNS: DNS settings in Settings.
22. Tailscale: From Store for remote access and Code Battle.
23. Phone Connection: Android + iPhone, notifications on laptop, gallery sync, files.
24. Cast: Cast Screen, Cast Window, Cast File, Cast Audio. To TV, phone, another LumOS PC. One Cast button, pick what and where.
25. Share: Share files, apps made in Forge, wallpapers, themes, with Guardian approval.
26. Backup: Modular Backup Skill. Destinations: USB, local folder, Google Drive, other LumOS PC. Encryption: encrypted / unencrypted. Compression: None / Fast / High / Ultra. Ultra is slow but tiny, perfect for USB. Fast is for daily. Schedule: Manual / Daily / Weekly. Buddy reminds if skipped.
27. Vault: Secure Vault for important files, locked, encrypted option.
28. Repair Mode: Self-diagnosis, Hermes Doctor + LumOS Health Guard, YOLO AI fixes with Guardian approval, fan / storage / driver check.
29. Power: Low Power / Balanced / High Power. Low: Local only, gateway paused, 3 Skills, light glass. Balanced: Local, gateway on, 6 Skills. High: Cloud allowed, gateway on, all Skills.
30. Fan Controls: Fan profiles manual / auto, in Settings.
31. Store: Proper Store with updates, Creative Pack, Dev Pack, Learn Pack, all downloadable.

## 9. PLAYGROUND + CODE BATTLE

Playground: AI Playground v2, in Learn Pack.
Code Battle: INSIDE Playground, not separate app.
- Host: One person taps Host Battle, LumOS makes room code.
- Join: Same WiFi or via Tailscale, unlimited contestants.
- Scoreboard: Offline scoreboard on Host PC, syncs when back online if user wants.
- AI Help: Buddy help with hints, NOT full answer, plus search from Wikipedia or similar, offline Wiki first, web if online.
Forge: Create apps, offline local coder, online online model, share via Share.

## 10. DAILY SYSTEM

Notification Summary: Buddy summarizes notifications, throws away noise. Options: Morning only, Morning + Evening twice a day, Daily at night, Weekly on Sunday.
Weekly Usage: Every Sunday, private, local, nothing leaves PC. App time, Focus time, learning time, battery health, storage, temps, one Buddy suggestion. Guardian sees Learner version, Learner sees own version.
Journal: Daily Journal, auto from Voice Notes, tasks, learning.

## 11. SETUP WIZARD - YOU MUST BUILD THIS, FULLY - NON-NEGOTIABLE

Build a graphical Setup Wizard that runs on first boot after install. It must be glassy, macOS-style, accessible, with Back / Next / Skip, progress bar, and it must NOT crash if user skips a step. It must save state so if PC reboots mid-setup, it resumes where it left off. It must work on 1024x600 low-res dv6 screen.

Wizard screens in exact order:

Screen 0 - Welcome: LumOS logo, Welcome to LumOS, language picker (English, Arabic, French, Spanish, + more), accessibility quick toggle (big text, high contrast, text-to-speech), button Start Setup.

Screen 1 - WiFi + Updates: List WiFi networks, connect, test internet. Checkbox: Check for updates on first boot (default ON). Show Ubuntu 24.04 LTS version, show Updatable until April 2029. Button Next. If no WiFi, button Continue Offline.

Screen 2 - Profiles: Create Guardian profile: Name, password, PIN. Then Create Learner profile: Name, age, avatar, password optional. Button Add Another Learner. Explain Guardian approves installs, Exam Mode, sharing, cloud use. Validation: Guardian password required, Learner name required.

Screen 3 - Hermes Brain: Explain: LumOS is powered by Hermes Agent, brain on device, Skills on device. Show Hermes version, show hermes doctor status (run hermes doctor, show green / yellow / red). Button: Run Hermes Doctor Again. Checkbox: Allow Hermes to auto-update (default ON, user can turn off). Explain: Hermes update / doctor / gateway are Hermes stuff, LumOS calls them. Button Next.

Screen 4 - Gateway: Title: Connect Buddy to your phone. Explain gateway runs on device. List: Telegram, WhatsApp, Signal, Discord, Slack. For each, button Link, shows QR / code via hermes gateway setup. Button Skip Linking, gateway still installed. Show gateway status: Installed, Linked / Not Linked. Button Next.

Screen 5 - Models: Title: Pick your brain. Show two cards: Local (Qwen 3.5 0.8B, default, offline, private, fast) and Cloud (Nous Portal / OpenRouter / OpenAI, smarter, needs internet). Local picker: dropdown Qwen 3.5 0.6B, Qwen 3.5 0.8B (default selected), Qwen 3.5 1.7B, Custom path. Cloud picker: provider dropdown, API key field (masked), Test Connection button. Mode picker: Prefer Local / Prefer Cloud / Auto (Auto default). Button Next. If no internet, force Local, show note.

Screen 6 - Skills: List all v1 Skills from Section 8, with toggle On/Off. Default ON: Buddy, Brief, Tasks, Butler, Split Learn, Offline Wiki, Translator, Eye Care, Accessibility, Backup, Vault, Repair, Power, Store. Default OFF for low RAM: Garden, Dreams, Arcade, Radio (Playful). Show RAM estimate: If you turn on X Skills, estimated idle RAM Y MB. Button: Use Recommended (default). Button Next.

Screen 7 - Playful + Appearance: Playful Mode toggle On/Off, explain Garden, Dreams, Arcade, Radio. Wallpaper picker: show 6 wallpapers, 3 dark, 3 light, pick one. Theme: Light / Dark / Auto. Button Next.

Screen 8 - Backup + Privacy: Backup setup: Destination dropdown USB / Local / Google Drive / Later. Encryption toggle, Compression dropdown None / Fast / High / Ultra. Schedule Manual / Daily / Weekly. Privacy: Checkbox: Keep all memory on device (default ON), Checkbox: Allow cloud model calls (default OFF for Learner, ON for Guardian if they enable). Button Next.

Screen 9 - Finish: Summary of all choices: Profiles, Hermes version, Gateway status, Model, Skills count, Playful, Wallpaper, Backup. Button: Finish Setup. On Finish, run hermes update, run first Brief, create first Journal entry, reboot to desktop. Show Confetti-free, calm success screen: LumOS is ready.

Wizard technical requirements:
- Built as a Python + GTK / Qt app, or HTML + Electron-style, but MUST work on Xfce, low RAM, offline.
- State file: ~/.lumos/setup-state.json, resume on reboot.
- Logs: ~/.lumos/setup.log, every step logged.
- If any step fails, show friendly error, button Retry, button Skip, never crash.
- Accessibility: Keyboard navigation, screen reader labels, big text mode.
- Must be tested in QEMU on 3GB RAM VM.

## 12. GITHUB ACTIONS - YOU MUST USE GITHUB ACTIONS TO BUILD - NON-NEGOTIABLE

Do NOT build ISO manually on your local machine and upload it. Use GitHub Actions so the build is reproducible, logged, and downloadable.

Create file .github/workflows/build-lumos.yml in the repo. It must:

- Trigger: on push to main, on workflow_dispatch, on release.
- Runner: runs-on: ubuntu-24.04
- Steps:
  1. Checkout repo
  2. Free disk space (remove unused tools, docker images)
  3. Install build tools: sudo apt update, install cubic, xorriso, isolinux, syslinux-utils, squashfs-tools, genisoimage, wget, curl, git
  4. Cache Ubuntu 24.04.3 LTS ISO download: Download from https://releases.ubuntu.com/24.04/ubuntu-24.04.3-desktop-amd64.iso, verify SHA256 from https://releases.ubuntu.com/24.04/SHA256SUMS
  5. Run build script: ./scripts/build-lumos.sh --base ubuntu-24.04.3-desktop-amd64.iso --output LumOS-v1-FULL.iso
  6. Build script must: unpack ISO, unpack squashfs, chroot install LumOS packages (xfce4, plank, ulauncher, vlc, cheese, etc.), copy LumOS layer (Skills, Setup Wizard, wallpapers, configs) into /opt/lumos/, install Hermes Agent base, install Ollama + Qwen 3.5 0.8B model cache if possible, clean apt, repack squashfs with xz, rebuild ISO with xorriso, with volume ID LumOS-v1-FULL
  7. Test: Boot ISO in QEMU for 60 seconds, check it reaches login, check Setup Wizard launches, upload QEMU log as artifact. If QEMU test fails, fail the workflow.
  8. Upload artifact: LumOS-v1-FULL.iso, plus SHA256SUMS, plus BUILD-LOG.txt
  9. On tag v1.0, create GitHub Release with ISO attached.

- The workflow file must be committed, not just described.
- Provide scripts/build-lumos.sh in repo, fully working, with set -e, logging, error handling.
- Provide README-BUILD.md explaining how Actions build works, how to trigger it, how to download artifact.

## 13. TESTING / ACCEPTANCE CRITERIA - MUST PASS

- ISO boots in QEMU with 3GB RAM, reaches login.
- Install completes on dv6-like VM, no driver errors for GMA 4500MHD.
- After install, Setup Wizard runs, completes all 9 screens, resumes after reboot.
- hermes --help works, hermes doctor passes, hermes update works, hermes gateway setup works.
- Local model Qwen 3.5 0.8B responds offline: hermes + Buddy can open app, explain text, translate.
- Skills toggle works: Turning off Garden, Dreams, Arcade, Radio hides them, RAM drops.
- Split Learn: Can open 2, 4, 6 splits, resize, fullscreen.
- Backup: Can backup to USB with encrypted + Ultra compression, restore works.
- Updates: sudo apt update works, hermes update works.
- Idle RAM after clean boot with Low Power: under 800 MB, target 600-700 MB.

## 14. DELIVERABLES

- GitHub repo with full source, .github/workflows/build-lumos.yml, scripts/build-lumos.sh, setup wizard source, LumOS layer, wallpapers.
- GitHub Actions run that produces LumOS-v1-FULL.iso as artifact.
- GitHub Release v1.0 with ISO + SHA256SUMS.
- README.md with install instructions: Flash ISO to USB with Balena Etcher / Rufus / dd, boot dv6, install, run Setup Wizard.
- BUILD-LOG.txt from Actions run.

## 15. CONSTRAINTS - DO NOT BREAK THESE

- One version only, v1. Do not add v2/v3 features.
- Do not add Lumos Quest, XP, badges, gamification.
- Do not add Community, it is parked.
- Do not rebrand hermes update / doctor / gateway as LumOS. Keep them as Hermes.
- Do not use non-LTS Ubuntu. Must be Ubuntu 24.04.3 LTS, updatable.
- Do not fake the ISO. If build fails, log the error and fix it, do not upload a fake file.
- Do not remove any feature from Section 8. All are v1.
- Setup Wizard is required. Do not skip it.
- GitHub Actions is required. Do not build manually only.

Build it now. Start with repo structure, then Setup Wizard, then build scripts, then GitHub Actions workflow, then test in QEMU, then release.
