# telegram.py
import os
import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes


# Configurar logs básicos
# logging.basicConfig(
#     format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
#     level=logging.INFO
# )

# Cargar el token desde variables de entorno
TOKEN = "7811575621:AAGyZ3oqmO-mAOXttM1nDuvXzL0TunW7_PE"

# Variable global para guardar el chat_id del último usuario que interactuó
CHAT_ID = "5674178195"
app: Application = None # type: ignore

# --- Handlers básicos ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global CHAT_ID
    print(CHAT_ID)
    CHAT_ID = update.effective_chat.id # pyright: ignore[reportOptionalMemberAccess]
    await update.message.reply_text("✅ Bot de alertas activado. Te avisaré aquí cuando haya un ataque 🚨") # type: ignore

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Comandos disponibles:\n/start → activar alertas\n/help → esta ayuda") # type: ignore

# --- Inicializar aplicación ---
def run_bot():
    global app
    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))

    logging.info("Bot en ejecución...")
    app.run_polling()

# --- Función para enviar alertas externas ---
async def send_alert(message: str):

    global CHAT_ID, app
    
    if CHAT_ID:
        await app.bot.send_message(chat_id=CHAT_ID, text=f"🚨 ALERTA: {message}")
    else:
        logging.warning("⚠️ Ningún chat registrado. Usa /start en Telegram primero.")

