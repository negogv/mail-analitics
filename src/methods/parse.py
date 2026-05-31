def check_filetype(path: str):
    with open(path, "r") as f:
        f_str = f.read()

    f_start = f_str[:30]

    if f_start.lower().startswith("<!doctype html>"):
        ext = "html"
