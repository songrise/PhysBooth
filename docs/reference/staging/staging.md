<!-- status: ready -->
<!-- staging/staging -->

Connect an image proposal generator and a pose lifting provider on the host.

## Python interface

{{signature}}

## Parameters

{{parameters}}

## Example

{{example}}

## Behavior

{{returns}}

Each view produces one calibrated image proposal. The lifting provider combines the images into one [SMPLXPose](#ref-staging-smplx-pose). More views require more proposal calls.

{{related}}
