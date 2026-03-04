from __future__ import annotations

import pyotp


def main() -> None:
    secret = pyotp.random_base32()
    totp = pyotp.TOTP(secret)

    print(f"CONTROL_TOTP_SECRET={secret}")
    print(f"Current code: {totp.now()}")


if __name__ == "__main__":
    main()
