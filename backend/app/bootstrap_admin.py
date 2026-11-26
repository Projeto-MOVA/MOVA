import getpass

import pyotp
from sqlalchemy import select

from app.db import SessionLocal, initialize_database
from app.models import User
from app.security import encrypt_sensitive, hash_password


def main() -> None:
    email = input("Administrator email: ").strip().lower()
    name = input("Administrator name: ").strip()
    password = getpass.getpass("Password (minimum 12 characters): ")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters.")
    initialize_database()
    db = SessionLocal()
    try:
        if db.scalar(select(User.id).where(User.email == email)):
            raise SystemExit("That email already exists.")
        secret = pyotp.random_base32()
        user = User(
            email=email,
            name=name,
            phone="",
            cpf_ciphertext=encrypt_sensitive(""),
            password_hash=hash_password(password),
            role="owner",
            totp_ciphertext=encrypt_sensitive(secret),
            address_line="",
            address_number="",
            neighborhood="",
            city="",
            state="",
            postal_code="",
        )
        db.add(user)
        db.commit()
        print("Administrator created. Register this TOTP URI in an authenticator now:")
        print(pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="Fitness Store"))
        print("The secret will not be shown again.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
