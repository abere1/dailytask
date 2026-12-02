import models


async def get_user_or_prompt(update, context=None):
    user = models.get_user(update.effective_chat.id)
    if user is None:
        await update.effective_chat.send_message("Please send /start first.")
    return user