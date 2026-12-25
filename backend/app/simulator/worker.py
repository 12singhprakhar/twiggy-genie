import logging
from threading import Event

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.services.orders import advance


def run(engine: Engine, interval: int, stop: Event) -> None:
    while not stop.is_set():
        try:
            with Session(engine) as db, db.begin():
                count = advance(db, interval)
        except SQLAlchemyError as exc:
            logging.getLogger("twiggy").error(
                "simulator_batch_failed", extra={"error_type": type(exc).__name__}
            )
            stop.wait(5)
        else:
            if count < 50:
                stop.wait(1)
