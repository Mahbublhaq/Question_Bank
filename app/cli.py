import click
from sqlalchemy import select

from app.db import db_manager
from app.models import LogsBase, MainBase, User
from app.services.security import hash_password, validate_new_password


def create_all_tables():
    MainBase.metadata.create_all(db_manager.engines["main"])
    LogsBase.metadata.create_all(db_manager.engines["logs"])


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        """Create all tables in both databases (safe to run again)."""
        create_all_tables()
        click.echo("Tables created in main and logs databases.")

    @app.cli.command("create-superadmin")
    @click.option("--code", prompt="Login ID")
    @click.option("--name", prompt="Full name")
    @click.password_option()
    def create_superadmin(code, name, password):
        """Create the first Super Admin account."""
        err = validate_new_password(password)
        if err:
            raise click.ClickException(err)
        create_all_tables()
        with db_manager.session_scope("main") as s:
            if s.execute(select(User).where(User.user_code == code)).scalar_one_or_none():
                raise click.ClickException("This ID already exists.")
            s.add(User(user_code=code, full_name=name, role="super_admin",
                       password_hash=hash_password(password)))
        click.echo(f"Super Admin '{code}' created.")
