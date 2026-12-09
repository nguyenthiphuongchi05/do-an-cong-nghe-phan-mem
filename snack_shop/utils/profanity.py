"""Lọc từ thô tục / xúc phạm trong đánh giá (tiếng Việt).

Nguyên tắc: chỉ khớp theo TỪ nguyên vẹn để tránh xóa nhầm (ví dụ "ngủ" khác "ngu", "đụng" khác "đụ").
- Danh sách có dấu: so khớp trên văn bản gốc (chữ thường).
- Danh sách viết tắt / không dấu: so khớp trên văn bản đã bỏ dấu (dm, vcl, dit me...).
Bộ lọc dựa trên danh sách nên không bắt được hết; nhân sự vẫn có thể tick xóa tay.
"""
import re
import unicodedata

# từ / cụm có dấu
ACCENTED = [
    "đụ", "địt", "đéo", "lồn", "cặc", "buồi", "đĩ", "đĩ điếm", "ngu", "đồ ngu", "óc chó", "thằng chó", "con chó đẻ",
    "đồ chó", "chó chết", "mẹ mày", "đồ khốn", "khốn nạn", "thằng khốn", "súc vật", "đồ súc sinh", "mất dạy",
    "đồ điên", "thằng điên", "con điên", "cút đi", "chết mẹ", "mả mẹ", "đần độn",
    # --- bổ sung ---
    "đụ má", "đụ mẹ", "đụ con mẹ", "địt mẹ", "địt con mẹ", "địt bố", "địt cụ", "đm", "đmm", "đcm", "đkm", "đcmm", "đmnr",
    "con đĩ", "thằng đĩ", "đồ đĩ", "đĩ mẹ", "đĩ thõa", "đĩ thỏa", "điếm", "con điếm", "gái điếm", "phò", "con phò",
    "thằng ngu", "ngu ngốc", "ngu xuẩn", "ngu si", "ngu dốt", "ngu như bò", "ngu như chó", "đần", "thằng đần",
    "khùng", "thằng khùng", "con khùng", "đồ khùng", "dở hơi", "đồ dở hơi", "thằng thần kinh", "đồ thần kinh",
    "chó má", "chó đẻ", "đồ chó má", "lũ chó", "bọn chó", "chó săn", "đồ con chó", "cái đồ chó",
    "mẹ kiếp", "mẹ nó", "má mày", "bố mày", "cha mày", "ông nội mày", "con mẹ mày", "mẹ cha mày", "mả cha", "mả bố", "mồ tổ",
    "cứt", "ỉa", "đồ cứt", "ăn cứt", "ăn đầu buồi", "đầu buồi", "đầu bò", "đầu đất", "óc lợn", "óc bò", "óc cứt", "não phẳng",
    "thằng lồn", "con lồn", "mặt lồn", "mặt cặc", "bú cặc", "bú buồi", "bú lồn", "liếm lồn", "vãi lồn", "vãi cứt", "vãi đái",
    "chết tiệt", "chết đi", "đi chết đi", "chết toi", "đồ chết tiệt", "đồ trời đánh", "thằng trời đánh", "ôn dịch", "đồ ôn dịch",
    "vô học", "đồ vô học", "thất học", "thằng vô học", "đồ mất dạy", "thằng mất dạy", "con mất dạy", "khốn kiếp", "đồ khốn kiếp",
    "thằng ranh", "con ranh", "đồ ranh con", "thằng đểu", "đồ đểu", "đểu cáng", "đê tiện", "đồ đê tiện", "hèn hạ", "đồ hèn",
    "thối tha", "đồ thối tha", "đồ bố đời", "bố đời", "đồ rác rưởi", "đồ phản bội", "đồ hạ đẳng",
    "đồ vô dụng", "đồ bỏ đi", "thằng bất lương", "đồ lưu manh", "lưu manh", "thằng lưu manh",
    "bố láo", "láo toét", "láo lếu", "hỗn láo", "thằng hỗn", "con hỗn", "câm mồm", "câm họng", "im mồm", "cút xéo", "cút ngay",
    "biến đi", "xéo đi", "đồ rẻ rách", "đồ ăn cắp", "đồ lừa bịp", "thằng lừa đảo", "đồ giả dối", "đồ dối trá", "đồ bẩn thỉu",
    "thằng nghiện", "đồ nghiện", "đồ mọi", "đồ quê mùa", "đồ nhà quê", "thằng ăn mày", "đồ ăn mày", "đồ ăn xin",
    "đồ hâm", "thằng hâm", "con hâm", "đồ rồ", "thằng rồ", "con rồ", "đồ ngốc", "thằng ngốc", "con ngốc", "đồ điên khùng",
    "đồ thất đức", "thất đức", "đồ bất nhân", "đồ vô lương tâm", "vô lương tâm", "đồ táng tận lương tâm", "táng tận lương tâm",
        "đồ ngu dốt", "đồ dốt nát", "dốt nát", "đồ óc chó", "thằng óc chó", "con óc chó", "đồ óc lợn", "thằng óc lợn",
]
# viết tắt / không dấu (so khớp sau khi bỏ dấu, đ -> d)
PLAIN = [
    "dm", "dmm", "dcm", "dkm", "vcl", "vkl", "cmm", "clm", "clgt", "dit me", "dit con me", "du ma", "du me", "dm may",
    "deo", "lol", "cac", "con cac", "oc cho", "thang cho", "do cho", "cho chet", "me may", "ngu nhu", "ngu vcl",
    # --- bổ sung ---
    "dcmm", "dcmnr", "dmnr", "dmcs", "dkmm", "vcc", "vcll", "vkll", "dmmm", "vlon", "vlol", "vailon", "vai lon", "vl", "cmn", "cmnr", "cmnl", "clmm", "cln",
    "dit bo", "dit cu", "dit con me may", "dit ba", "dit me may", "du con me", "du ba", "du ma may", "duma", "dume", "ditme", "ditmemay",
    "me kiep", "me no", "con me may", "bo may", "ong noi may", "cha may", "ma may", "me cha may", "ma cha", "ma bo",
    "dm thang", "dm con", "dm lu", "dmm may", "dcm may", "vcl vcl", "vkl vkl", "vl vl", "dit nhau", "dit cmm",
    "thang lon", "mat lon", "mat cac", "bu cac", "bu buoi", "bu lon", "liem lon", "vai lon", "vai cut", "dau buoi",
    "an cut", "an dau buoi", "oc lon", "oc cut", "oc bo", "oc lon", "oc cho", "cho de", "cho ma", "do cho ma", "lu cho", "bon cho",
    "ngu xuan", "ngu si", "ngu ngoc", "ngu nhu bo", "ngu nhu cho", "ngu nhu lon",
    "di me", "di me may", "thang dau", "do deu", "deu cang", "mat day", "do mat day", "vo hoc", "that hoc",
    "kho nan", "do khon nan", "do khon kiep", "thang khon", "do khon", "thang dien", "do suc vat",
    "cut di", "cut xeo", "cut ngay", "bien di", "xeo di", "cam mom", "cam hong", "im mom", "chet tiet", "chet di", "chet toi",
]
# "cac" / "lol" / "deo" đứng riêng dễ nhầm với "các", "đeo" → chỉ dùng khi viết hoàn toàn không dấu trong văn bản gốc
_AMBIGUOUS_PLAIN = {"cac", "lol", "deo"}


def _strip(text: str) -> str:
    text = text.lower().replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _normalize(text: str) -> str:
    text = re.sub(r"(.)\1{2,}", r"\1\1", text)                      # đmmmm -> đmm
    text = re.sub(r"(?<=\b\w)[.\-_*]+(?=\w\b)", "", text)           # đ.m -> đm
    return text


def _compile(words):
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")(?!\w)")


_ACC_RE = _compile(ACCENTED)
_PLAIN_RE = _compile([w for w in PLAIN if w not in _AMBIGUOUS_PLAIN])
_AMB_RE = _compile(_AMBIGUOUS_PLAIN)


def find_profanity(text: str):
    """Trả về danh sách từ thô tục tìm thấy (rỗng nếu sạch)."""
    if not text:
        return []
    low = _normalize(text.lower())
    found = [m.group(0) for m in _ACC_RE.finditer(low)]
    plain = _normalize(_strip(text))
    found += [m.group(0) for m in _PLAIN_RE.finditer(plain)]
    # từ dễ nhầm: chỉ tính khi bản gốc cũng viết không dấu đúng như vậy (không phải "các", "đeo"...)
    found += [m.group(0) for m in _AMB_RE.finditer(low)]
    return sorted(set(found))


def has_profanity(text: str) -> bool:
    return bool(find_profanity(text))
