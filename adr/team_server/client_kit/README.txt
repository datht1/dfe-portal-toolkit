DFE-TECH Simulation Hub - trust the certificate on a PC (one time)

1. Copy this folder to the PC (or open it from the network share).
2. Double-click install_dfe_certificate.cmd and answer "Yes" in the Windows security dialog.
3. Close every Chrome / Edge window, then open https://ws02:8443 - the "Not secure" warning is gone.

Notes
- This installs dfe_tech_root_ca.crt (the DFE-TECH root certificate) for the current Windows user only.
  For all users of a PC, an administrator runs:  certutil -addstore Root dfe_tech_root_ca.crt
- Firefox: Settings > Privacy & Security > Certificates > View Certificates > Authorities > Import (tick "websites").
- Use the name ws02 or WS02 or 192.168.1.30 in the address; other names are not in the certificate.
- The root certificate is valid 10 years; the server certificate can be renewed without touching the PCs again.

Remote access over Tailscale (03-Dec-2026)
- Install Tailscale on the PC and sign in to the DFE-TECH tailnet.
- Install the certificate with install_dfe_certificate.cmd (once), restart the browser.
- Open https://ws02.tail87b0f0.ts.net:8443  (or https://100.74.207.43:8443)
