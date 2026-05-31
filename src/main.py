import os
from typing import Tuple

from base import lg
from methods.get_msgs import extract_text, get_msg, get_inbox_list


#                {'id': '19de6d77d09d10da', 'threadId': '19de6d77d09d10da'},
#                {'id': '19dd899ab3ebb375', 'threadId': '19dd899ab3ebb375'},
#                {'id': '19dad46d1d5d863a', 'threadId': '19dad46d1d5d863a'},
#                {'id': '19da977cfb9af6f6', 'threadId': '19da977cfb9af6f6'},
#                {'id': '19da92dc94692935', 'threadId': '19da92dc94692935'},

# msg_ids = (
#     "19e6c0e0e1c5f11a",
#     "19e6bfea325c2542",
#     "19e6a39e8b6b0877",
#     "19e63ea8ee3559a2",
#     "19e4b6558341e3d7",
#     "19e30e7ee56694fa",
#     "19e1c10f04aa1035",
#     "19e1af1c3fd7f65b",
#     "19e036f873808d6d",
#     "19e012ee81f3015e",
#     "19dfcec820389874",
# )


# def parse_list(messages: Tuple[str]):
#     for msg_id in messages:
#         path = f"/home/negogv/Dev/mail-analitics/parsed/{msg_id}"
#         if os.path.exists(path):
#             lg.warning("The path already exist!. The process is stopped")
#             return
#         os.makedirs(path)

#         msg = get_msg(msg_id)
#         extract_text(msg, f"{path}/body.txt", f"{path}/ext.txt")
#     lg.info("Done!")


def main():
    # print(extract_text("19e6bfea325c2542", "/home/negogv/Dev/mail-analitics/src/tmp/msgTXT-19e6bfea325c2542.html"))
    # parse_list(msg_ids)
    get_inbox_list()


if __name__ == "__main__":
    main()
