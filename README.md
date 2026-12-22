# Open Sound Control (OSC) plugin for OpenC3 COSMOS 

<p align="center">
  <img src="public/store_img.jpg" alt="Open Sound Control (OSC) for COSMOS" width="400">
</p>

Open Sound Control (OSC) for COSMOS: commands go out as OSC messages, incoming OSC becomes telemetry.
Works with any OSC app (Sonic Pi, SuperCollider, TouchOSC, Max, Pure Data).

- `OSC SEND`: any `ADDRESS` with `ARGS` as a JSON list, e.g. `[60, 0.5, "piano"]`
- `OSC MESSAGE` (tlm): any message without its own packet
- Your own packets: add `META OSC_ADDRESS /path`; parameters/items are the arguments in order

## Sonic Pi quick start

1. In Sonic Pi, open Prefs > IO and enable the incoming OSC server.
   If nothing plays, also allow OSC from other computers.
2. Paste this into an empty buffer and press Run (again after pressing Stop):

```ruby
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
```

3. In Script Runner, run `OSC/procedures/sonic_pi_demo.py`, or use the buttons on the `OSC CONTROL` screen.

- `OSC PLAY`, `OSC SAMPLE`, `OSC ALERT`: commands for this listener
- `OSC/procedures/sonify.py`: plays any telemetry item as notes, with an alert when its limits state changes

## Setup

| Variable | Default |
| --- | --- |
| `osc_host` | `host.docker.internal` |
| `osc_port` | `4560` (Sonic Pi) |
| `osc_listen_port` | `4570` |

To receive OSC, publish the listen port in `compose.override.yaml` and restart COSMOS:

```yaml
services:
  openc3-operator:
    ports:
      - "127.0.0.1:4570:4570/udp"
```

## Build and test

```bash
rake build VERSION=1.0.0
cd ../cosmos/openc3/python && uv run pytest ../../../openc3-cosmos-osc/test
```
