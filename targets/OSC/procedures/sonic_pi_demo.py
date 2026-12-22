"""Sonic Pi demo: plays a beat, a melody and the alert sounds.

1. In Sonic Pi, open Prefs > IO and enable the incoming OSC server.
   If nothing plays, also allow OSC from other computers.
2. Paste this into an empty buffer and press Run (again after pressing Stop):

    live_loop :cosmos_play do
      use_real_time
      n, amp, release, name = sync "/osc*/cosmos/play"
      name = name.to_s.to_sym
      name = :beep unless synth_names.to_a.include?(name)
      synth name, note: n, amp: amp, release: release
    end

    live_loop :cosmos_sample do
      use_real_time
      amp, rate, name = sync "/osc*/cosmos/sample"
      name = name.to_s.to_sym
      sample name, amp: amp, rate: rate if all_sample_names.to_a.include?(name)
    end

    live_loop :cosmos_alert do
      use_real_time
      level, = sync "/osc*/cosmos/alert"
      notes = [[72, 76, 79], [67, 67], [84, 78, 84, 78, 84, 78]][level.to_i] || []
      in_thread do
        notes.each do |n|
          synth [:pretty_bell, :beep, :square][level.to_i], note: n, amp: 0.6, release: 0.3
          sleep 0.15
        end
      end
    end

3. Start this script.
"""

TARGET = "<%= target_name %>"
MELODY = [60, 63, 67, 70, 72, 70, 67, 63]


def play(note, **options):
    cmd(TARGET, "PLAY", {"NOTE": note, **options})


def sample(name, **options):
    cmd(TARGET, "SAMPLE", {"NAME": name, **options})


set_line_delay(0)

print("Beat and melody")
for step in range(32):
    if step % 4 == 0:
        sample("bd_haus")
    if step % 4 == 2:
        sample("drum_cymbal_closed", AMP=0.4)
    if step >= 8:
        play(MELODY[step % 8], AMP=0.6, RELEASE=0.4, SYNTH="piano")
    wait(0.2)

for level in ("GREEN", "YELLOW", "RED"):
    print(f"{level} alert")
    cmd(TARGET, "ALERT", {"LEVEL": level})
    wait(1.5)
