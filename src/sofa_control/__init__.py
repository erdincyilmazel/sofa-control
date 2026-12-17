"""sofa-control: drive a Sofabaton hub from scripts, AI agents and apps."""

__version__ = "0.1.0"


def main() -> None:
    from .cli import main as _main

    _main()
