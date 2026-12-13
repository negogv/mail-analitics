from typing import ByteString, Dict, List, Mapping

import requests
from environs import env
from requests.models import Response
from rich.console import Console

env.read_env()
ROOT_URL = env.str("ROOT_URL")
console = Console()


def get_req(
    endpoint: str,
    headers: Dict | None = None,
    params: Dict[str, str] | str | bytes | None = None,
    body: Dict[str, str] | str | bytes | None = None,
    cookies: Dict[str, str] | None = None,
    json: Dict | None = None,
    files: tuple[str | None, ByteString]
    | tuple[str | None, ByteString, str]
    | tuple[str | None, ByteString, str, Mapping[str, str]]
    | None = None,
) -> Response:
    full_url = ROOT_URL + endpoint
    response = requests.get(url=full_url, headers=headers, params=params, data=body, cookies=cookies, json=json, files=files)
    response.raise_for_status()

    return response


def post_req(
    endpoint: str,
    headers: Dict | None = None,
    params: Dict[str, str] | str | bytes | None = None,
    body: Dict[str, str] | str | bytes | None = None,
    cookies: Dict[str, str] | None = None,
    json: Dict | None = None,
    files: tuple[str | None, ByteString]
    | tuple[str | None, ByteString, str]
    | tuple[str | None, ByteString, str, Mapping[str, str]]
    | None = None,
) -> Response:
    full_url = ROOT_URL + endpoint
    response = requests.post(url=full_url, headers=headers, params=params, data=body, cookies=cookies, json=json, files=files)
    response.raise_for_status()

    return response


def patch_req(
    endpoint: str,
    headers: Dict | None = None,
    params: Dict[str, str] | str | bytes | None = None,
    body: Dict[str, str] | str | bytes | None = None,
    cookies: Dict[str, str] | None = None,
    json: Dict | None = None,
    files: tuple[str | None, ByteString]
    | tuple[str | None, ByteString, str]
    | tuple[str | None, ByteString, str, Mapping[str, str]]
    | None = None,
) -> Response:
    full_url = ROOT_URL + endpoint
    response = requests.patch(url=full_url, headers=headers, params=params, data=body, cookies=cookies, json=json, files=files)
    response.raise_for_status()

    return response


def delete_req(endpoint: str, cookies: dict[str, str] | None = None) -> Response:
    response = requests.delete(url=ROOT_URL + endpoint, cookies=cookies)
    response.raise_for_status()
    return response


def print_choice(choices: List[str]):
    for number, choice in enumerate(choices, start=1):
        console.print(f"[bold cyan]({number})[/] - {choice}")
