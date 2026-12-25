# VPN and Remote Access Troubleshooting Policy

- **Policy ID**: POL-IT-002
- **Category**: Information Technology
- **Notice**: Fictional Demonstration Data for ResolveAI (not a real company policy).

## Approved VPN Client and Authentication

Employees must use the corporate WireGuard-based VPN client (ResolveVPN v4.2 or newer) with SSO and MFA authentication. Personal VPN services and split-tunneling overrides are not permitted on company-managed devices.

## Common Connection Drops and DNS Issues

If the VPN disconnects frequently or internal hostnames fail to resolve:
1. Verify local internet stability and switch from guest or public Wi-Fi to a trusted network.
2. Disconnect and reconnect ResolveVPN, then flush the local DNS cache.
3. Confirm the device system clock is synchronized automatically, as clock skew exceeding 2 minutes causes certificate and MFA token validation failures.

## Regional Gateway Selection

Employees should connect to the nearest regional VPN gateway (`us-east`, `eu-west`, or `ap-south`) for optimal latency. If a gateway experiences packet loss above 5%, switch to the secondary regional gateway and report the incident to IT Network Operations.

## Escalating Persistent VPN Failures

If VPN authentication fails after 3 attempts or drops persist for more than 15 minutes, employees should collect client logs via `ResolveVPN -> Diagnostics -> Export Logs` and attach them to an IT support ticket. Never disable the host firewall to work around VPN errors.
