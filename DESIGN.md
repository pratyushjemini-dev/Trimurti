# TRIMURTI — Design Direction

Identity: a private personal AI operating system. NARAD is the conversational
face; the HUD shows what the system is actually doing, nothing more.

## Visual language
- Dark HUD: background `#060911`, surface `#0a101f`, card `#0d1527`.
- Accents: cyan `#00f0ff` (primary/action), saffron `#FF6B00` (identity/warmth),
  gold `#FFD700` sparingly for emphasis. Emerald = reported healthy, rose = error/stop.
- Type: Chakra Petch for display/labels, Inter for body, JetBrains Mono for
  telemetry and status. Status text is mono, uppercase, short.
- Hairline borders (`rgba(0,240,255,0.14)`), small radii, restrained glow.
  No decorative gradients on body text, no stock imagery, no emoji as icons
  (Lucide icons only).

## Anti-slop rules (binding)
1. **No fake telemetry.** A status, count, latency, device or model is shown
   only if the backend reported it. Unknown renders as `UNKNOWN` / `—`, never
   as ONLINE/READY/a plausible default.
2. **No simulated success.** If no provider answered, say so
   (`NO PROVIDER // NOT A MODEL RESPONSE`). Never dress a fallback as a result.
3. **Real labels.** Buttons say what they do ("Delete conversation", not
   "Purge"). Counts come from data, never hardcoded.
4. **Copy is specific.** No generic AI marketing lines, no invented stats,
   no version badges standing in for missing data.
5. **Accessibility is not optional:** visible `:focus-visible` outline,
   `prefers-reduced-motion` honoured, zoom never disabled, 44px minimum
   touch targets on coarse pointers, icon buttons carry `aria-label`s,
   body text contrast ≥ 4.5:1 on the HUD background.
6. **Portrait first (9:16):** single column, sidebars become drawers
   (max 88vw), composer stays reachable at the bottom, no horizontal
   overflow at 320px width. Desktop adds the telemetry rail; it never
   becomes required to complete a task.
7. **Motion means state.** Animation indicates listening/thinking/speaking
   or a transition; ambient motion is subtle and stops under reduced-motion.
8. Comments explain *why*, not *what*; no banner/slop comments in new code.

## Layout
- Left drawer: conversations, Smriti, Knowledge, Agent Tools, Settings.
- Centre: chat stream + composer (voice, dry-run, stop, transmit).
- Right rail/drawer: system status, provider, task engine, subsystem status.
- Subsystem panel lists all ten subsystems; unreported ones show `UNKNOWN`.
