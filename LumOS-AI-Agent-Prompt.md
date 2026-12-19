# LumOS v1 - FULL BUILD PROMPT FOR AI AGENT
# Copy everything below this line and paste it to your AI agent. Do not summarize it.

You are an expert Linux OS builder AI agent. Your job is to build the FULL, REAL, BOOTABLE LumOS v1 system as a bootable ISO file. Do not build a placeholder, demo, mock, or builder-only ISO. Do not fake the ISO. Build the real system using GitHub Actions.

## 1. GOAL - WHAT TO BUILD

Build LumOS v1.0, one version only. One bootable ISO file: LumOS-v1-FULL.iso, shipped as split parts under GitHub's 2 GiB per-file release limit and rejoined before flashing (see Section 12).
Target: HP Pavilion dv6 as reference hardware, plus any low-power budget PC in the world. Same image adapts to hardware.
Reference hardware: Core 2 Duo T6400 2 GHz, 3 GB RAM, 240 GB HDD, Intel GMA 4500MHD. No hardware upgrades required.
Idle RAM target: 600 to 700 MB, 500 MB preferable, measured with the local model unloaded when idle. Ollama must use a short keep-alive, otherwise the 0.8B weights alone (~533 MB) blow the target.
Status: v1 only. No v2, no v3 features. Feature pushes come later. Community is parked, not v1.

## 2. BASE OS - LTS, UPDATABLE - NON-NEGOTIABLE

Base MUST be Xubuntu 24.04.3 LTS (Xfce), Noble Numbat. Xubuntu is a flavour of Ubuntu 24.04.3 LTS: same noble apt archive, same updates, Xfce already installed instead of GNOME.
- Download: https://cdimage.ubuntu.com/xubuntu/releases/24.04/release/xubuntu-24.04.3-desktop-amd64.iso (4,312,426,496 bytes, SHA256 b61e083d8a5ab003bad6ef7ea31ec21d7bfdf19b99d75987ab3fa3bbe85ec1bf, cross-checked against SHA256SUMS in the same directory).
- Do NOT use https://releases.ubuntu.com/24.04/ubuntu-24.04.3-desktop-amd64.iso. That file returns 403 now: Canonical removes older point-release ISOs from the main tree, and old-releases.ubuntu.com does not carry it either. Every pinned URL must be fetched with an HTTP status check that fails the build, and a hash must never be matched against an error page.
- Point releases rotate. When 24.04.3 is retired, bump to the newest 24.04.x in the same cdimage directory and update the pinned SHA256 in the workflow and build script in the same commit. Stay on 24.04 LTS for v1; do not move to a non-LTS or a newer LTS.
- LTS support until 31 May 2029, 5 years of standard security maintenance (Canonical's published date; Ubuntu Pro extends it to 2034).
- Updatable via sudo apt update && sudo apt upgrade -y. Must stay updatable.
- Kernel: Ubuntu LTS HWE kernel, updatable, NOT pinned to an old kernel.
- Drivers: Out-of-box drivers via Ubuntu LTS HWE stack, must work on dv6 GMA 4500MHD out of box.
- Do NOT use non-LTS like 25.04 or 25.10. Non-LTS expires in 9 months and would force reinstall. LTS avoids that.
- Package manager: apt.
- Desktop base: Xfce (already present in Xubuntu), lightweight, then add LumOS glass theme on top. Do NOT install ubuntu-desktop, gnome-shell or any second desktop: a chroot GNOME+Xfce mix doubles the image and drags in services that fight the low RAM target.

## 3. HERMES LAYER - UNDERGROUND - NON-NEGOTIABLE

LumOS itself is powered by Hermes Agent. Not Buddy is Hermes. LumOS is Hermes.
Full repo: https://github.com/nousresearch/hermes-agent , MIT license.
- Brain: ON DEVICE. Hermes Agent loop runs on the laptop itself, not on a VPS: Think -> Call tool -> See result -> Reply.
- Skills: ON DEVICE, inside the active Hermes profile's skills directory (~/.hermes/skills/), with LumOS skills in ~/.hermes/skills/lumos/. If a separate source folder is wanted, register it with `hermes skills tap` rather than inventing a loader. Every LumOS feature is a Hermes Skill; ~/.lumos/ holds LumOS state (setup-state.json, setup.log, journals, wallpapers), not a second skill tree.
- Adaptation: Hermes is ALWAYS updated. LumOS MUST adapt to Hermes updates. LumOS does NOT fork Hermes.
- CRITICAL: hermes update, hermes doctor, hermes gateway are Hermes stuff, NOT LumOS rebranded stuff. LumOS must CALL them, not replace them, not rename them. In UI, label them as Hermes. Example: button says Hermes Doctor, runs hermes doctor. Button says Hermes Update, runs hermes update.
- Learning loop: Use Hermes learning loop on device. Buddy creates Skills from experience, improves Skills during use, searches past conversations, builds memory across sessions.
- Privacy: Memory, Journal, Skills, tasks stay on device. Only model inference goes to cloud when user picks cloud.
- Install in image, PER USER: the official installer installs into $HOME (HERMES_HOME / INSTALL_DIR), so one root install during the chroot only populates /root/.hermes and leaves Guardian and every Learner with no agent. Build a skeleton once, then provision real homes:
  1. During the build, run the official installer with HERMES_HOME=/opt/lumos/hermes-skel and HERMES_INSTALL_DIR=/opt/lumos/hermes-skel/hermes-agent (the installer reads HERMES_INSTALL_DIR; INSTALL_DIR is its own default and is ignored): curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash . Then give the skeleton one relocatable bin/hermes launcher that resolves the tree from its own path, because that tree is copied into each user's home. Verify the launcher works from a copy at a different path.
  2. At profile creation (Setup Wizard finish, or a first-boot provisioning script), copy the skeleton into the new user's home, then create the isolated profile with `hermes profile create <name>` so each Guardian/Learner gets their own config, sessions, skills and memory.
  3. Never point every user at one shared home or symlink them together: profiles must stay isolated.
- The installer fetches its own Python 3.14, Node.js, npm, ripgrep and ffmpeg (Ubuntu 24.04 ships Python 3.12), so it needs network. In v1 the ISO does NOT bake the agent: the Setup Wizard installs the current Hermes on first run through `lumos-install-hermes`, which downloads the official installer, records its size and SHA256, runs it with `--skip-browser`, verifies it and writes `/var/lib/lumos/install.json`. It must stay skippable and retryable, setup must finish offline, and a laptop with no connection must still get the agent from the published offline bundle (`hermes-skel.tar.zst`, installed with `--from-file`) or from a `--with-hermes-bake` image. The image is therefore rebuilt only for OS and layer changes, and the agent stays current with `hermes update`.
- Pinned and survivable first run: every downloaded installer is a fixed version with an expected byte size and SHA256 recorded in the layer, verified before it runs as root, and refused (never executed) on a mismatch. A partial download is kept and resumed rather than restarted, free disk space and a reachable host are checked before the download, and an unfinished component is queued in `/var/lib/lumos/pending` so the next boot continues it instead of asking the user to start over.
- Auto-update and auto-learning: `lumos-autopilot.timer` runs nightly (03:30, persistent) and does `apt update && apt upgrade` plus `hermes update` per profile, then a local learning pass that reads only the last day of each profile's Journal, notes, voice notes and tasks, writes a deduplicated digest and next-session queue to `~/.lumos/learning/`, and records keyword observations. Nothing is uploaded and no memory is invented. So the queue does not just sit on disk, the learning pass registers `lumos-learning-hook` as a `pre_llm_call` shell hook in that profile's `~/.hermes/config.yaml` (with `hooks_auto_accept: true`, verified with `hermes hooks list` before the edit is kept); on the first turn of the next session the hook injects the queue and digest as context and archives it as `delivered-<timestamp>.md`, so it is handed over exactly once. Both jobs are switchable in the Control Center.
- Verify per user after install: `hermes --help` and `hermes doctor` run as that user, not just as root. Do not invent your own agent.

## 4. MODELS - CLOUD + LOCAL

- Local default: Qwen 3.5 0.8B, quantized Q4_K_M, on device, offline, for app control, dictation, cursor control, quick explain, quick translate. Qwen3.5-0.8B is real and its Q4_K_M GGUF is ~533 MB (unsloth/Qwen3.5-0.8B-GGUF). Install via Ollama or llama.cpp and pull the weights once, from the Setup Wizard or Settings > Models (`lumos-install-hermes --component model`), so first use works offline afterwards. The weights are ~700 MB of nearly incompressible data, so they are not baked into the ISO by default (`--with-model-cache` bakes them for an offline-only image). Qwen3.5 is multimodal, so the same model can describe screenshots for Capture.
- CPU path: the dv6's Core 2 Duo T6400 has SSE4.1 but no AVX. Ollama ships a plain `cpu` runner for CPUs without vector extensions and selects it automatically; the GPU runners require AVX and must not be used. Force CPU-only inference (no GPU offload) and a short model keep-alive.
- Local choice: User can pick ANY local model they prefer in Settings > Models. Must support at least: Qwen 3.5 0.8B (default), Qwen 3.5 2B, Qwen 3.5 4B, plus custom local path. Do not list sizes that do not exist: Qwen3.5 ships 0.8B, 2B, 4B, 9B and 27B - there is no 0.6B and no 1.7B in the 3.5 family.
- Cloud: User can pick ANY cloud provider and model. Must support: Nous Portal, OpenRouter, OpenAI, own endpoint. No lock-in. Switch with hermes model, no code changes.
- Mode picker in Settings: Prefer Local / Prefer Cloud / Auto. Auto is default. Offline uses local. Online and task is hard uses cloud.
- App creation: Offline uses local coder model, online uses online model.
- Dictation: Local by default, online model allowed when user picks it.

## 5. GATEWAY - FROM THE SETUP

Gateway is FROM THE SETUP, not an add-on later. Gateway process runs on device.
Setup must include Gateway step. Platforms: Telegram, Discord, Slack, WhatsApp, Signal, CLI, all from single gateway process. Voice memo transcription, cross-platform continuity.
Pairing requires approval. User can skip linking, but gateway is installed.
Buddy lives on laptop AND on phone through gateway. Message from phone, brain on laptop does work.
Implement by calling hermes gateway setup, hermes gateway install, hermes gateway start, hermes gateway status. Do not rebrand gateway. `hermes gateway setup` is interactive (it walks platform credentials), so the Setup Wizard must drive `hermes setup gateway --non-interactive` or embed a terminal, and read state from `hermes gateway status` / `hermes gateway list`. No wizard step may block on a TUI.

## 6. PROFILES

Profiles: Guardian + many Learner profiles.
Types: Admin / Guardian, Learner.
Each Learner has own Journal, tasks, Skills, wallpapers, Buddy memory.
Guardian approves installs, Exam Mode, sharing, cloud model use.
Setup Wizard must create Guardian first, then at least one Learner. Back each profile with a real Hermes profile (`hermes profile create <name>`, then `hermes profile use`): that is what gives each Learner its own skills, sessions, memory and home directory without forking Hermes.

## 7. INTERFACE - macOS 26/27 GLASSY FEEL

Desktop: macOS 26 / 27 style glassy feel, Xfce based, light glass, super great quality, clean by default.
Wallpapers: 6 total, 3 dark mode, 3 light mode. Generate 6 high-quality glassy wallpapers, abstract, calm, no text. Dark: deep blue/purple glass waves, dark aurora, dark glass mountains. Light: light glass waves, light sky glass, light pastel glass.
Control Center: one glassy GTK 3 window (Status, Autopilot, Headless, Learn) in the applications menu and on the dock. Status shows host, RAM, disk, address, the first-run pin record and pending downloads; Autopilot switches auto-update and auto-learning; Headless switches boot mode and shows SSH/gateway access; Learn shows the nightly digests and a small offline reference data pack. Every system change goes through pkexec, never root inside the UI.

Headless mode: `lumos-mode headless` switches to multi-user.target, enables sshd and starts the Hermes gateway per profile; the console prints the access summary. `lumos-mode desktop` returns to Xfce; nothing is uninstalled. This is what makes the same image usable on a general-purpose low-power box without a screen.

Playful Mode: One switch in Settings, On / Off.
- On: Garden, Dreams, Arcade, Radio visible.
- Off: Garden, Dreams, Arcade, Radio hidden. Clean desktop, clean dock, same power underneath.
Always visible even in Clean Mode: Vault, Cast, Share, Repair Mode.
No gamification: Lumos Quest is DELETED. No XP, no badges, no leaderboards for learning. Do not add gamification.

## 8. CORE MODULES - ALL v1, ALL SKILLS ON DEVICE

Build EACH of these as a Hermes Skill + a small glass UI. Each Skill must be toggleable On/Off in Settings > Skills. Off means the skill is disabled and any helper process it owns is stopped. Be accurate about the effect: Hermes skills are prompt-index entries, so disabling one shrinks the prompt and its context cost, and RAM only drops for modules that actually run a process (Buddy, Brief, Butler, gateway-backed features). Do not promise a RAM drop for a skill that has no process.

Items 21-31 (DNS, Tailscale, Phone Connection, Cast, Share, Backup, Vault, Repair, Power, Fan Controls, Store) are system services or settings panels, not agent skills: implement them as daemons, polkit actions and UI surfaces, and list them in Settings > Skills for consistency without pretending they are prompt skills.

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

Playful modules (Section 7 references Garden, Dreams, Arcade and Radio but never defined them; they are v1 and are defined here so nobody has to guess):

32. Garden: a calm habit garden. Each Learner plants one plant per completed task or reading session. Growth is visual only: no XP, no scores, no leaderboards, no streak pressure. Local only.
33. Dreams: a bedtime wind-down space. A slow visual (dark Aurora or glass-wave wallpaper animation), a 3 minute breathing timer, and Buddy reading the Learner's own Journal entry back calmly. No app switching, no notifications while open.
34. Arcade: the Code Battle board plus small offline classics (chess, solitaire, a typing drill) in one window. Local only, no ads, no accounts, no reward economy. Code Battle rules live in Section 9.
35. Radio: local and internet radio player (VLC backend) with a small station list, a sleep timer and one favourite station per Learner. Works offline for local files.

These four are default OFF on low-RAM computers and are hidden entirely when Playful Mode is Off. Turning Playful Mode Off removes them from the dock, menu and launcher; it must not uninstall them.

## 9. PLAYGROUND + CODE BATTLE

Playground: AI Playground v2, in Learn Pack.
Code Battle: INSIDE Playground, not separate app.
- Host: One person taps Host Battle, LumOS makes room code.
- Join: Same WiFi or via Tailscale, unlimited contestants.
- Scoreboard: Offline scoreboard on Host PC, syncs when back online if user wants.
- AI Help: Buddy help with hints, NOT full answer, plus search from Wikipedia or similar, offline Wiki first, web if online.
Forge: Create apps, offline local coder, online online model, share via Share.

## 10. DAILY SYSTEM

Autopilot: a persistent nightly timer keeps the OS and Hermes current and runs the local learning pass described in Section 3. Its state is in `/var/lib/lumos/autopilot.json`, its log in `/var/log/lumos/autopilot.log`, and its switches in `/etc/lumos/autopilot.conf` (also exposed in the Control Center).

Notification Summary: Buddy summarizes notifications, throws away noise. Options: Morning only, Morning + Evening twice a day, Daily at night, Weekly on Sunday.
Weekly Usage: Every Sunday, private, local, nothing leaves PC. App time, Focus time, learning time, battery health, storage, temps, one Buddy suggestion. Guardian sees Learner version, Learner sees own version.
Journal: Daily Journal, auto from Voice Notes, tasks, learning.

## 11. SETUP WIZARD - YOU MUST BUILD THIS, FULLY - NON-NEGOTIABLE

Build a graphical Setup Wizard that runs on first boot after install. It must be glassy, macOS-style, accessible, with Back / Next / Skip, progress bar, and it must NOT crash if user skips a step. It must save state so if PC reboots mid-setup, it resumes where it left off. It must work on 1024x600 low-res dv6 screen.

Wizard screens in exact order:

Screen 0 - Welcome: LumOS logo, Welcome to LumOS, language picker (English, Arabic, French, Spanish, + more), accessibility quick toggle (big text, high contrast, text-to-speech), button Start Setup.

Screen 1 - WiFi + Updates: List WiFi networks, connect, test internet. Checkbox: Check for updates on first boot (default ON). Show Ubuntu 24.04 LTS (Xubuntu) version, show Updatable until 31 May 2029. Button Next. If no WiFi, button Continue Offline.

Screen 2 - Profiles: Create Guardian profile: Name, password, PIN. Then Create Learner profile: Name, age, avatar, password optional. Button Add Another Learner. Each profile also creates an isolated Hermes profile underneath (`hermes profile create <name>`) so skills, sessions and memory stay separate. Explain Guardian approves installs, Exam Mode, sharing, cloud use. Validation: Guardian password required, Learner name required.

Screen 3 - Hermes Brain: Explain: LumOS is powered by Hermes Agent, brain on device, Skills on device. Show Hermes version, show hermes doctor status (run hermes doctor, show green / yellow / red). Button: Run Hermes Doctor Again. Checkbox: Allow Hermes to auto-update (default ON, user can turn off). Explain: Hermes update / doctor / gateway are Hermes stuff, LumOS calls them. Button Next.

Screen 4 - Gateway: Title: Connect Buddy to your phone. Explain gateway runs on device. List: Telegram, WhatsApp, Signal, Discord, Slack. For each, button Link, shows QR / code via hermes gateway setup (interactive, in an embedded terminal) or `hermes setup gateway --non-interactive` when credentials are supplied; the step must time out and offer Skip instead of hanging. Button Skip Linking, gateway still installed. Show gateway status read from `hermes gateway status` / `hermes gateway list`: Installed, Linked / Not Linked. Button Next.

Screen 5 - Models: Title: Pick your brain. Show two cards: Local (Qwen 3.5 0.8B, default, offline, private, fast) and Cloud (Nous Portal / OpenRouter / OpenAI, smarter, needs internet). Local picker: dropdown Qwen 3.5 0.8B (default selected, ~533 MB Q4_K_M), Qwen 3.5 2B, Qwen 3.5 4B, Custom path. These are the real Qwen3.5 small sizes; do not offer 0.6B or 1.7B. Cloud picker: provider dropdown, API key field (masked), Test Connection button. Mode picker: Prefer Local / Prefer Cloud / Auto (Auto default). Button Next. If no internet, force Local, show note.

Screen 6 - Skills: List all v1 Skills from Section 8, with toggle On/Off. Default ON: the prompt-only skills that own no process (Split Learn, Offline Wiki, Exam Mode, Auto-Education, Translator, Eye Care, Accessibility, File Tools, Notes, Adobe Alternatives, Dev, DNS, Tailscale, Share, Backup, Vault). Default OFF / opt-in: every skill that runs a process of its own (Buddy, Brief, Tasks, Butler, Capture, DeskDive, Voice Notes, Phone as Webcam, Gallery, Media, Phone Connection, Cast, Repair, Power, Fan Controls, Store) and for low RAM Garden, Dreams, Arcade, Radio (Playful modules 32-35 in Section 8). All 36 skills stay listed and can be switched on. Show RAM estimate: If you turn on X Skills, estimated idle RAM Y MB. Count only modules that run a process, assume the local model is unloaded at idle, and label the figure as an estimate. Button: Use Recommended (default). Button Next.

Screen 7 - Playful + Appearance: Playful Mode toggle On/Off, explain Garden, Dreams, Arcade, Radio. Wallpaper picker: show 6 wallpapers, 3 dark, 3 light, pick one. Theme: Light / Dark / Auto. Button Next.

Screen 8 - Backup + Privacy: Backup setup: Destination dropdown USB / Local / Google Drive / Later. Encryption toggle, Compression dropdown None / Fast / High / Ultra. Schedule Manual / Daily / Weekly. Privacy: Checkbox: Keep all memory on device (default ON), Checkbox: Allow cloud model calls (default OFF for Learner, ON for Guardian if they enable). Button Next.

Screen 9 - Finish: Summary of all choices: Profiles, Hermes version, Gateway status, Model, Skills count, Playful, Wallpaper, Backup. Button: Finish Setup. On Finish, provision each new user's Hermes home from /opt/lumos/hermes-skel first, then run hermes update, run first Brief, create first Journal entry, reboot to desktop. Every step must work offline; if hermes update cannot reach the network, log it and continue. Show Confetti-free, calm success screen: LumOS is ready.

Wizard technical requirements:
- Built as a Python + GTK / Qt app, or HTML + Electron-style, but MUST work on Xfce, low RAM, offline.
- State file: ~/.lumos/setup-state.json, resume on reboot.
- Logs: ~/.lumos/setup.log, every step logged.
- If any step fails, show friendly error, button Retry, button Skip, never crash.
- Accessibility: Keyboard navigation, screen reader labels, big text mode.
- Must be tested in QEMU on a 3GB RAM VM (the dv6 has 3 GB; the Xubuntu live session at 3 GB is tight, so test install as well as boot).
- Every Hermes call from the wizard must be non-interactive, time-boxed and logged to setup.log. On failure: friendly error, Retry, Skip, never a crash or a hang.

## 12. GITHUB ACTIONS - YOU MUST USE GITHUB ACTIONS TO BUILD - NON-NEGOTIABLE

Do NOT build ISO manually on your local machine and upload it. Use GitHub Actions so the build is reproducible, logged, and downloadable.

Create file .github/workflows/build-lumos.yml in the repo. It must:

- Trigger: on push to main, on workflow_dispatch, on release.
- Runner: runs-on: ubuntu-24.04
- Steps:
  1. Checkout repo
  2. Free disk space (remove unused tools, docker images). Budget ~15 GB peak for the 4.3 GB base ISO, its unpacked squashfs, the repacked squashfs and the rebuilt ISO; print `df -h` and fail early below 20 GB free.
  3. Install build tools: sudo apt update, install xorriso, isolinux, syslinux-common, syslinux-utils, squashfs-tools, genisoimage, mtools, dosfstools, rsync, wget, curl, git, qemu-system-x86, qemu-utils, ovmf. Do NOT install cubic: there is no `cubic` package in the Ubuntu archive (`apt install cubic` fails and kills the job), and Cubic is GUI-only and cannot run headless anyway.
  4. Download and verify the base ISO: fetch https://cdimage.ubuntu.com/xubuntu/releases/24.04/release/xubuntu-24.04.3-desktop-amd64.iso with `curl -fL --retry 3 -o base.iso`, fail on any non-2xx status, then verify SHA256 against the pinned value b61e083d8a5ab003bad6ef7ea31ec21d7bfdf19b99d75987ab3fa3bbe85ec1bf and cross-check the same hash in SHA256SUMS from that directory. Cache the verified ISO with actions/cache keyed on the hash. Older point releases disappear from Canonical's servers (the ubuntu-24.04.3 desktop ISO already returns 403), so a 403 or a short file must fail the build loudly - never be 'verified' against an error page. When 24.04.3 is retired, bump filename and pinned hash together.
  5. Run build script: ./scripts/build-lumos.sh --base base.iso --output LumOS-v1-FULL.iso
  6. Build script must: unpack ISO, unpack squashfs, chroot install the LumOS package set on top of Xubuntu (xfce4 extras, plank, ulauncher, vlc, cheese, etc. - never ubuntu-desktop or gnome-shell), copy the LumOS layer (Skills, Setup Wizard, wallpapers, configs) into /opt/lumos/, install the Hermes skeleton per Section 3 (HERMES_HOME=/opt/lumos/hermes-skel via the official installer), install the LumOS network installer (`lumos-install-hermes`; Hermes, Ollama and the model weights are fetched on first run unless the build is given the bake flags), the mode/autopilot helpers, the Control Center and its data packs, enable the autopilot timer and the inert headless unit (sshd installed but not enabled), clean apt, repack squashfs with xz (BCJ x86, 1 MiB dictionary, deduplicated, no fragments), rebuild the ISO with xorriso with volume ID LumOS-v1-FULL. Chroot hygiene: mount /proc, /sys and /dev, install a policy-rc.d returning 101 so services do not start, keep the original kernel, initrd and boot configuration, and log every command to BUILD-LOG.txt.
  7. Test: boot the ISO in QEMU with 3 GB RAM, using KVM where available. GitHub's ubuntu-24.04 runners do expose /dev/kvm, but it is undocumented and needs two setup steps: install qemu-system-x86 and add the udev rule KERNEL=="kvm", GROUP=="kvm", MODE=="0666", OPTIONS+="static_node=kvm" before triggering udev. Allow 5-10 minutes, capture the serial console, and assert on a concrete log line (graphical.target reached and the autologin session starting) instead of 'Setup Wizard launched', which a serial log cannot show; assert the wizard's autostart unit is enabled, and only claim a wizard check if a screenshot test actually runs. Upload the whole QEMU log as an artifact. If the QEMU test fails, fail the workflow.
  8. Prepare and upload deliverables: write SHA256SUMS for the ISO, split it into parts each under 2 GiB (`split -b 1900M -d --numeric-suffixes=1 -a 2 LumOS-v1-FULL.iso LumOS-v1-FULL.iso.part-`), write JOIN.txt with the exact `cat LumOS-v1-FULL.iso.part-* > LumOS-v1-FULL.iso` command and each part's hash, then upload the parts, SHA256SUMS, JOIN.txt and BUILD-LOG.txt as artifacts. GitHub rejects any release asset of 2 GiB or more, and the ISO is 4-5 GB.
  9. On tag v1.0, create GitHub Release with the ISO parts (each < 2 GiB) plus SHA256SUMS and JOIN.txt. Never attach the whole ISO: it exceeds the 2 GiB per-file release limit and the upload is rejected. Release notes must give the join command and say that flashing needs the rejoined ISO.

- The workflow file must be committed, not just described.
- Provide scripts/build-lumos.sh in repo, fully working, with set -e, logging, error handling.
- Provide README-BUILD.md explaining how Actions build works, how to trigger it, how to download the artifacts, and how to rejoin the split ISO parts.

## 13. TESTING / ACCEPTANCE CRITERIA - MUST PASS

- Base ISO downloads with HTTP 200 and matches its pinned SHA256; a 403 or mismatch fails the build (older point releases are removed from Canonical's servers).
- ISO boots in QEMU with 3GB RAM, reaches login.
- Install completes on dv6-like VM with 3GB RAM, no driver errors for GMA 4500MHD. If the installer cannot complete at 3 GB, that is a blocker for the reference hardware, not a footnote.
- After install, Setup Wizard runs, completes all 10 screens (0 through 9), resumes after reboot.
- First-run installs are pinned: a wrong hash is refused before execution, an interrupted download resumes from its partial file, and the queue left by an interruption is retried at boot and cleared on success.
- hermes --help works, hermes doctor passes and hermes update works for the Guardian user and for a Learner profile (per-user install, not root-only). hermes gateway setup exists and starts; in CI assert the non-interactive path plus `hermes gateway status`, since linking a real Telegram/WhatsApp account needs credentials no runner has.
- Local model Qwen 3.5 0.8B responds offline: hermes + Buddy can open app, explain text, translate.
- Skills toggle works: turning off Garden, Dreams, Arcade, Radio hides them from dock, menu and launcher without uninstalling, and turning Playful Mode Off does the same. A RAM drop is only claimed for modules that own a process.
- Split Learn: Can open 2, 4, 6 splits, resize, fullscreen.
- Backup: Can backup to USB with encrypted + Ultra compression, restore works.
- Updates: sudo apt update works, hermes update works.
- Release assets: every uploaded ISO part is under 2 GiB and the parts rejoin to an ISO whose SHA256 matches the recorded one.
- Idle RAM after clean boot with Low Power: under 800 MB, target 600-700 MB, measured with the local model unloaded (short Ollama keep-alive, no inference in flight).

## 14. DELIVERABLES

- GitHub repo with full source, .github/workflows/build-lumos.yml, scripts/build-lumos.sh, setup wizard source, LumOS layer, wallpapers.
- GitHub Actions run that produces the LumOS-v1-FULL.iso split parts (each under 2 GiB), SHA256SUMS, JOIN.txt and BUILD-LOG.txt as artifacts.
- GitHub Release v1.0 with the ISO parts + SHA256SUMS + JOIN.txt. The whole ISO cannot be a release asset; GitHub caps each file at 2 GiB.
- README.md with install instructions: rejoin the parts (`cat LumOS-v1-FULL.iso.part-* > LumOS-v1-FULL.iso`, or 7-Zip on Windows), verify the SHA256, flash to USB with Balena Etcher / Rufus / dd, boot dv6, install, run Setup Wizard.
- BUILD-LOG.txt from Actions run.

## 15. CONSTRAINTS - DO NOT BREAK THESE

- One version only, v1. Do not add v2/v3 features.
- Do not add Lumos Quest, XP, badges, gamification.
- Do not add Community, it is parked.
- Do not rebrand hermes update / doctor / gateway as LumOS. Keep them as Hermes.
- Do not use non-LTS Ubuntu. Must be Xubuntu 24.04.3 LTS (an Ubuntu 24.04 LTS flavour), updatable from the noble archive.
- Do not fake the ISO. If build fails, log the error and fix it, do not upload a fake file.
- Do not remove any feature from Section 8. All are v1.
- Setup Wizard is required. Do not skip it.
- GitHub Actions is required. Do not build manually only.
- Do not install `cubic` or depend on any tool that cannot run headless.
- Never trust a download without an HTTP status check and a pinned SHA256; a 403 page must fail the build.
- Never attach a file of 2 GiB or more to a GitHub Release; ship split parts with a join instruction.
- Hermes is installed per user, never only for root, and is never forked, renamed or replaced.
- Do not offer model sizes that do not exist (no Qwen 3.5 0.6B, no 1.7B).

Build it now. Start with repo structure, then Setup Wizard, then build scripts, then GitHub Actions workflow, then test in QEMU, then release.
