import os


class Config:
    SECRET_KEY = os.environ.get(
        "SECRET_KEY",
        "ticklytics-development-key"
    )

    SQLALCHEMY_DATABASE_URI = "sqlite:///ticklytics.db"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
