# Password Reset and Account Security Policy

- **Policy ID**: POL-IT-001
- **Category**: Information Technology
- **Notice**: Fictional Demonstration Data for ResolveAI (not a real company policy).

## Password Complexity and Rotation

Corporate SSO passwords must be at least 14 characters long and include a mix of uppercase letters, lowercase letters, numbers, and symbols. Passwords must not reuse any of the previous 10 passwords. Routine forced rotation is not required unless compromise is suspected.

## Self-Service Password Reset

Employees who remember their current password or have enrolled MFA recovery methods can reset their password via the self-service portal at `sso.resolveai.demo/reset`. Password reset links expire after 15 minutes.

## Locked Accounts and IT Helpdesk Reset

Accounts automatically lock for 30 minutes after 5 consecutive failed sign-in attempts. If an employee is locked out or has lost their MFA device, they must contact the IT Helpdesk or submit an urgent access ticket; IT staff will verify identity via a live video check with a manager before issuing a temporary 2-hour reset token.

## Multi-Factor Authentication and Credential Hygiene

Multi-factor authentication (MFA) is mandatory for all corporate accounts, email, VPN, and cloud consoles. Employees must never share passwords, MFA codes, or API keys in chat, email, or source code repositories.
