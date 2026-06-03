from base import get_service
from analisis import show_inbox

from fastapi import FastAPI

app = FastAPI()


def main():
    service = get_service()
    show_inbox(service, 30)


if __name__ == "__main__":
    main()
