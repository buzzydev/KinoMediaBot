from aiogram.fsm.state import State, StatesGroup


class AddContent(StatesGroup):
    text = State()
    ctype = State()
    genres = State()
    poster = State()
    media = State()
    quality = State()


class AddEpisode(StatesGroup):
    code = State()
    season = State()
    number = State()
    media = State()
    quality = State()


class AdminFlow(StatesGroup):
    user_search = State()
    channel_add = State()
    channel_invite = State()
    genre_add = State()
    admin_add_id = State()
    edit_value = State()
    bc_message = State()
    bc_button = State()
