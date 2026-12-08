from aiogram.filters.callback_data import CallbackData


class ListCB(CallbackData, prefix="l"):
    k: str            # ro'yxat turi (popular, new, genre, search, fav ...)
    a: str = ""       # qo'shimcha argument (masalan janr ID)
    p: int = 1        # sahifa
    t: str = ""       # kontent turi filtri


class CC(CallbackData, prefix="c"):
    id: int           # kontent ID
    a: str            # amal
    ep: int = 0       # qism ID (yoki 'sn' amalida sahifa raqami)
    q: str = ""       # sifat (yoki 'sn' amalida rejim: d=yuklash)
    v: int = 0        # qo'shimcha son (baho, mavsum ID, sabab indeksi)


class SetCB(CallbackData, prefix="s"):
    a: str
    v: str = ""


class AdmCB(CallbackData, prefix="a"):
    a: str
    id: int = 0
    v: str = ""
    p: int = 1
