<!-- status: ready -->
<!-- replay/recorder -->

Attach a Recorder on the host before reset to keep a session for review or replay.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

Save the initial preview and a final photograph after panning. Run the [replay example](#ref-replay-replay/example) in the same Python process after the session closes.

{{example}}

## Behavior

{{returns}}

The writer records events and the selected images. Each new session gets its own directory. After closing the session, use the recorder’s path as the source for [replay](#ref-replay-replay).

{{related}}
