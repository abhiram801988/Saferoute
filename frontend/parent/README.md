# SafeRoute Parent App

The parent portal is served by the shared backend at `/parent/`.

Parents sign in with the account created in the school dashboard. The server returns only students linked to
that parent through the student-parent mapping. Live bus position is polled from recorded GPS data and journey
status is updated by RFID boarding/exit events.

## Free map provider

The parent portal uses Leaflet with OpenStreetMap tiles. It does not require a Google Maps API key.
Public OpenStreetMap tiles require attribution and are suitable for development and low-volume use.
