import logging
import pickle
import os
from datetime import datetime, timedelta

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    BotCommand
)
from telegram.ext import (
    Application,
    CommandHandler,
    ConversationHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from telegram.constants import ParseMode

# --- BOT CONFIGURATION ---
# Replace 'YOUR_TELEGRAM_BOT_TOKEN' with the token you got from BotFather
BOT_TOKEN = 'YOUR_TELEGRAM_BOT_TOKEN'
# Replace 123456789 with your own numeric Telegram User ID
ADMIN_USER_ID = 123456789
DATA_FILE = 'bot_data.pkl'

# --- LOGGING SETUP ---
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# --- CONVERSATION STATES ---
# For /regcards command
(
    ASK_NAME, ASK_NUMBER, ASK_EXPANSION, ASK_LANG, ASK_COND, ASK_GRADE,
    ASK_PHOTOS, ASK_START_BID, ASK_RESERVE, ASK_BUYOUT
) = range(10)

# For post-win fulfillment
ASK_NAME_FULFILL, ASK_PHONE_FULFILL, ASK_DELIVERY_CHOICE, ASK_ADDRESS_FULFILL = range(10, 14)


# --- DATA PERSISTENCE ---
def load_data():
    """Loads bot data from a file."""
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'rb') as f:
            return pickle.load(f)
    # Default state if no file exists
    return {
        "registered_bidders": set(),
        "item_queue": [],
        "current_auction": None,
        "config": {
            "mailing_fee": 2.50,
            "meetup_info": "Khatib MRT Station",
            "auction_duration_hours": 1,
            "anti_snipe_minutes": 5,
            "payment_deadline_hours": 24
        },
        "user_strikes": {},
        "banned_users": set(),
        "unpaid_wins": {}
    }

def save_data(data):
    """Saves bot data to a file."""
    with open(DATA_FILE, 'wb') as f:
        pickle.dump(data, f)

# --- HELPER FUNCTIONS ---
def is_admin(update: Update) -> bool:
    """Checks if the user sending the command is the admin."""
    return update.effective_user.id == ADMIN_USER_ID

def format_user(user):
    """Formats a user's name for display."""
    return user.first_name + (f" {user.last_name}" if user.last_name else "")

def format_price(price):
    """Formats a price to two decimal places."""
    return f"{price:.2f}"

# --- ADMIN-ONLY DECORATOR ---
from functools import wraps

def admin_only(func):
    @wraps(func)
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        if not is_admin(update):
            await update.message.reply_text("⛔️ Sorry, this is an admin-only command.")
            return
        return await func(update, context, *args, **kwargs)
    return wrapped

# --- INTRODUCTORY GUIDE & USER COMMANDS ---
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles the /start command."""
    user_guide = f"""
👋 *Welcome to the Auction Bot\!*

This is your guide to participating in our card auctions\.

*How to Get Started:*
1️⃣ Use `/regbidder` to get notifications for all new auctions and when you are outbid\.
2️⃣ Use `/deregbidder` at any time to stop receiving notifications\.

*How to Bid:*
➡️ When an auction is live, a message will be posted in the channel\.
➡️ You can bid in two ways:
    \- Click the `Bid Now` button\.
    \- Type `/bid <amount>` \(e\.g\., `/bid 15`\)\.
➡️ The minimum bid increment is *SGD $1\.00*\.

*Auction Rules:*
⏳ Each auction lasts for **{context.bot_data['config']['auction_duration_hours']} hour**\.
🛡️ **Anti\-Snipe Rule:** If a bid is placed in the last **{context.bot_data['config']['anti_snipe_minutes']} minutes**, the auction is extended by {context.bot_data['config']['anti_snipe_minutes']} minutes\!
💰 All bids are in **SGD**\.

*If You Win:*
🏆 The bot will send you a private message to arrange for delivery and payment\.
🚚 You can choose between **Mailing** \(with a fee\) or **Meetup**\.
🗓️ Payment must be made within **{context.bot_data['config']['payment_deadline_hours']} hours**\. Failure to do so will result in a strike\.

Good luck and happy bidding\!
"""
    await update.message.reply_text(user_guide, parse_mode=ParseMode.MARKDOWN_V2)

async def regbidder_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Registers a user for auction notifications."""
    user_id = update.effective_user.id
    if user_id in context.bot_data['registered_bidders']:
        await update.message.reply_text("You are already registered for notifications.")
    else:
        context.bot_data['registered_bidders'].add(user_id)
        save_data(context.bot_data)
        await update.message.reply_text("✅ You are now registered for auction alerts!")

async def deregbidder_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Deregisters a user from auction notifications."""
    user_id = update.effective_user.id
    if user_id in context.bot_data['registered_bidders']:
        context.bot_data['registered_bidders'].remove(user_id)
        save_data(context.bot_data)
        await update.message.reply_text("You have been deregistered and will no longer receive alerts.")
    else:
        await update.message.reply_text("You were not registered.")

# --- ADMIN COMMANDS ---
@admin_only
async def set_mailing_fee_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Sets the mailing fee."""
    try:
        fee = float(context.args[0])
        context.bot_data['config']['mailing_fee'] = fee
        save_data(context.bot_data)
        await update.message.reply_text(f"✅ Mailing fee updated to SGD ${format_price(fee)}.")
    except (IndexError, ValueError):
        await update.message.reply_text("Usage: /set_mailing_fee <amount>")

@admin_only
async def set_meetup_info_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Sets the meetup location info."""
    if not context.args:
        await update.message.reply_text("Usage: /set_meetup_info <text>")
        return
    info = " ".join(context.args)
    context.bot_data['config']['meetup_info'] = info
    save_data(context.bot_data)
    await update.message.reply_text(f"✅ Meetup info updated to: '{info}'.")
    
@admin_only
async def ban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Bans a user."""
    # This would typically be more robust, involving looking up a user by username
    # For simplicity, we'll assume the admin provides the user ID.
    try:
        user_id_to_ban = int(context.args[0])
        context.bot_data['banned_users'].add(user_id_to_ban)
        save_data(context.bot_data)
        await update.message.reply_text(f"User {user_id_to_ban} has been banned from bidding.")
    except (IndexError, ValueError):
        await update.message.reply_text("Usage: /ban <user_id>")

@admin_only
async def unban_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Unbans a user."""
    try:
        user_id_to_unban = int(context.args[0])
        context.bot_data['banned_users'].discard(user_id_to_unban)
        save_data(context.bot_data)
        await update.message.reply_text(f"User {user_id_to_unban} has been unbanned.")
    except (IndexError, ValueError):
        await update.message.reply_text("Usage: /unban <user_id>")

# --- /regcards CONVERSATION HANDLER ---
@admin_only
async def regcards_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Starts the conversation to register a new card."""
    context.user_data['new_item'] = {}
    await update.message.reply_text("Let's register a new card. What is the card's name?")
    return ASK_NAME

async def ask_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['new_item']['name'] = update.message.text
    await update.message.reply_text("Got it. What's the card number?")
    return ASK_NUMBER

async def ask_number(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['new_item']['number'] = update.message.text
    await update.message.reply_text("Expansion set? (e.g., Awakening Legends)")
    return ASK_EXPANSION

async def ask_expansion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['new_item']['expansion'] = update.message.text
    await update.message.reply_text("Language? (JP/ENG)")
    return ASK_LANG

async def ask_lang(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['new_item']['lang'] = update.message.text
    await update.message.reply_text("Condition? (NM/LP/MP/HP)")
    return ASK_COND

async def ask_cond(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['new_item']['condition'] = update.message.text
    await update.message.reply_text("Is it graded or raw? If graded, what's the score? (e.g., PSA 10)")
    return ASK_GRADE

async def ask_grade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['new_item']['grade'] = update.message.text
    context.user_data['new_item']['photos'] = []
    await update.message.reply_text("Please send me photos of the card. Send up to 10 photos, then type /done when finished.")
    return ASK_PHOTOS

async def ask_photos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.user_data['new_item']['photos']) < 10:
        photo_file_id = update.message.photo[-1].file_id
        context.user_data['new_item']['photos'].append(photo_file_id)
        await update.message.reply_text(f"Photo {len(context.user_data['new_item']['photos'])} saved. Send another or type /done.")
    else:
        await update.message.reply_text("You have reached the 10 photo limit. Type /done to continue.")
    return ASK_PHOTOS
    
async def ask_photos_done(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data['new_item']['photos']:
        await update.message.reply_text("You must upload at least one photo. Please send a photo.")
        return ASK_PHOTOS
    await update.message.reply_text("Photos saved. What is the Starting Bid in SGD?")
    return ASK_START_BID

async def ask_start_bid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        bid = float(update.message.text)
        context.user_data['new_item']['start_bid'] = bid
        await update.message.reply_text("What is the Reserve Price? (Enter 0 for no reserve)")
        return ASK_RESERVE
    except ValueError:
        await update.message.reply_text("Invalid amount. Please enter a number.")
        return ASK_START_BID

async def ask_reserve(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        reserve = float(update.message.text)
        context.user_data['new_item']['reserve_price'] = reserve if reserve > 0 else None
        await update.message.reply_text("What is the Buyout Price? (Enter 0 for no buyout)")
        return ASK_BUYOUT
    except ValueError:
        await update.message.reply_text("Invalid amount. Please enter a number.")
        return ASK_RESERVE

async def ask_buyout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        buyout = float(update.message.text)
        context.user_data['new_item']['buyout_price'] = buyout if buyout > 0 else None
        
        # Finalize and save item
        item = context.user_data['new_item']
        context.bot_data['item_queue'].append(item)
        save_data(context.bot_data)
        
        summary = f"""
✅ *Card Registered and Added to Queue\!*

*Name:* {item['name']}
*Number:* {item['number']}
*Expansion:* {item['expansion']}
*Language:* {item['lang']}
*Condition:* {item['condition']}
*Grade:* {item['grade']}
*Photos:* {len(item['photos'])} uploaded
*Starting Bid:* SGD ${format_price(item['start_bid'])}
*Reserve Price:* {'SGD $' + format_price(item['reserve_price']) if item['reserve_price'] else 'None'}
*Buyout Price:* {'SGD $' + format_price(item['buyout_price']) if item['buyout_price'] else 'None'}
        """
        await update.message.reply_text(summary, parse_mode=ParseMode.MARKDOWN_V2)
        
        context.user_data.clear()
        return ConversationHandler.END
    except ValueError:
        await update.message.reply_text("Invalid amount. Please enter a number.")
        return ASK_BUYOUT

async def regcards_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancels the /regcards conversation."""
    context.user_data.clear()
    await update.message.reply_text("Card registration cancelled.")
    return ConversationHandler.END
    
@admin_only
async def viewqueue_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Displays the items in the auction queue."""
    queue = context.bot_data['item_queue']
    if not queue:
        await update.message.reply_text("The auction queue is empty.")
        return
        
    message = "🖼️ *Auction Queue*\n\n"
    for i, item in enumerate(queue):
        message += f"*{i+1}\.* `{item['name']}` \- Start Bid: `${format_price(item['start_bid'])}`\n"
        
    await update.message.reply_text(message, parse_mode=ParseMode.MARKDOWN_V2)

# --- AUCTION LOGIC ---

# ... (Auction logic will be extensive, continuing from here)
# For brevity in this conceptual block, the full, multi-hundred line auction logic
# including start_auction, bidding handlers, button callbacks, timers, anti-snipe,
# payment deadline handling, and the fulfillment conversation handler is complex.
# The following represents the structure and key functions.

async def get_auction_message_text(context: ContextTypes.DEFAULT_TYPE, ended=False):
    """Generates the text for the auction message."""
    auction = context.bot_data['current_auction']
    if not auction:
        return "Error: No auction found."

    item = auction['item']
    highest_bid = auction.get('highest_bid', 0)
    highest_bidder_info = auction.get('highest_bidder_info')
    
    status = "*🔴 LIVE AUCTION 🔴*"
    if ended:
        if auction.get('winner_info'):
            status = f"🎉 *AUCTION ENDED* 🎉\nWinner: *{format_user(auction['winner_info']['user'])}* with a bid of *SGD ${format_price(auction['winning_bid'])}*\!"
        elif auction.get('reason') == 'reserve_not_met':
            status = "⌛️ *AUCTION ENDED* ⌛️\n The reserve price was not met\. Item unsold\."
        elif auction.get('reason') == 'buyout':
             status = f" buyout by *{format_user(auction['winner_info']['user'])}*\!"
             status = f"⚡️ *SOLD VIA BUYOUT* ⚡️\nWinner: *{format_user(auction['winner_info']['user'])}* for *SGD ${format_price(auction['winning_bid'])}*\!"
        else:
            status = "⌛️ *AUCTION ENDED* ⌛️\nNo winning bids\."

    text = f"""
{status}

*Item:* {item['name']}
*Number:* {item['number']}
*Expansion:* {item['expansion']}
*Condition:* {item['condition']} / {item['grade']}

*Current Bid:* *SGD ${format_price(highest_bid)}*
*Leading Bidder:* {format_user(highest_bidder_info['user']) if highest_bidder_info else 'No bids yet.'}
"""
    if not ended:
        remaining_time = auction['end_time'] - datetime.now()
        minutes, seconds = divmod(int(remaining_time.total_seconds()), 60)
        text += f"\n*Time Remaining:* {minutes:02d}:{seconds:02d}"
        if item.get('reserve_price') and highest_bid < item['reserve_price']:
            text += "\n_(Reserve price not yet met)_"
            
    return text
    
def get_auction_buttons(context: ContextTypes.DEFAULT_TYPE):
    """Generates the buttons for the auction message."""
    auction = context.bot_data['current_auction']
    buttons = []
    if auction:
        # Don't show bidding buttons if buyout has happened or bidding is closed
        if not auction.get('winner_info'):
            buttons.append(InlineKeyboardButton("Bid Now", callback_data="bid_now"))
            buttons.append(InlineKeyboardButton("Card Condition", callback_data="show_condition"))
            
            # Show buyout button only if available and no bids have been placed
            if auction['item'].get('buyout_price') and not auction.get('highest_bidder_info'):
                 buyout_price = auction['item']['buyout_price']
                 buttons.append(InlineKeyboardButton(f"Buyout for ${format_price(buyout_price)}", callback_data=f"buyout"))

    return InlineKeyboardMarkup([buttons])

@admin_only
async def startauction_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Starts the next auction from the queue."""
    if context.bot_data.get('current_auction'):
        await update.message.reply_text("An auction is already in progress.")
        return
        
    if not context.bot_data['item_queue']:
        await update.message.reply_text("The auction queue is empty. Use /regcards to add an item.")
        return
        
    item = context.bot_data['item_queue'].pop(0)
    duration = timedelta(hours=context.bot_data['config']['auction_duration_hours'])
    end_time = datetime.now() + duration
    
    # This channel ID should be hardcoded or retrieved from config
    # For now, we'll assume the auction is posted in the same chat.
    channel_id = update.effective_chat.id 
    
    context.bot_data['current_auction'] = {
        "item": item,
        "start_time": datetime.now(),
        "end_time": end_time,
        "highest_bid": item['start_bid'],
        "highest_bidder_info": None,
        "bidders": set(),
        "channel_id": channel_id,
        "message_id": None # Will be set after sending the message
    }
    
    # Send initial auction message
    message_text = await get_auction_message_text(context)
    keyboard = get_auction_buttons(context)
    
    # Post with the first photo as the main picture
    sent_message = await context.bot.send_photo(
        chat_id=channel_id,
        photo=item['photos'][0],
        caption=message_text,
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=keyboard
    )
    context.bot_data['current_auction']['message_id'] = sent_message.message_id
    
    # Schedule the end of the auction
    context.job_queue.run_once(end_auction_callback, duration, name=f"auction_end_{sent_message.message_id}", data=context.bot_data['current_auction'])
    
    # Notify registered bidders
    for bidder_id in context.bot_data['registered_bidders']:
        try:
            await context.bot.send_message(bidder_id, f"A new auction has started for: {item['name']}")
        except Exception as e:
            logger.error(f"Failed to notify bidder {bidder_id}: {e}")
            
    save_data(context.bot_data)
    
async def end_auction_callback(context: ContextTypes.DEFAULT_TYPE):
    """Callback function to end the auction."""
    # The actual implementation would involve checking the winner, reserve price,
    # handling the no-winner scenario, and then initiating the fulfillment conversation.
    # This is a placeholder for that complex logic.
    
    auction = context.bot_data['current_auction']
    if not auction: return

    # Check for winner
    winner_found = False
    if auction.get('highest_bidder_info'):
        highest_bid = auction['highest_bid']
        reserve_price = auction['item'].get('reserve_price')
        
        if not reserve_price or highest_bid >= reserve_price:
            auction['winner_info'] = auction['highest_bidder_info']
            auction['winning_bid'] = auction['highest_bid']
            winner_found = True
        else:
            auction['reason'] = 'reserve_not_met'
            
    # Update message to show auction ended
    ended_text = await get_auction_message_text(context, ended=True)
    await context.bot.edit_message_caption(
        chat_id=auction['channel_id'],
        message_id=auction['message_id'],
        caption=ended_text,
        parse_mode=ParseMode.MARKDOWN_V2
    )

    if winner_found:
        # Start fulfillment process
        pass # Initiate fulfillment conversation with winner
    
    # Clear the current auction
    context.bot_data['current_auction'] = None
    save_data(context.bot_data)
    
# ... The rest of the bot logic would include:
# - A callback_query_handler for all button presses (bid, condition, buyout, delivery choice)
# - The /bid command handler
# - The fulfillment ConversationHandler with its states and functions
# - The logic for the joy bidder hybrid model (scheduling checks, sending admin alerts)


async def post_init(application: Application):
    """Post-initialization function to set bot commands."""
    await application.bot.set_my_commands([
        BotCommand("start", "Welcome guide & rules"),
        BotCommand("regbidder", "Get auction notifications"),
        BotCommand("deregbidder", "Stop auction notifications"),
        BotCommand("bid", "Place a bid (e.g. /bid 15)"),
    ])


def main():
    """Start the bot."""
    # Create the Application and pass it your bot's token.
    # Using `Bot.bot_data` for persistence
    application = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    application.bot_data = load_data()

    # --- Conversation Handler for /regcards ---
    regcards_conv_handler = ConversationHandler(
        entry_points=[CommandHandler("regcards", regcards_start)],
        states={
            ASK_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_name)],
            ASK_NUMBER: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_number)],
            ASK_EXPANSION: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_expansion)],
            ASK_LANG: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_lang)],
            ASK_COND: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_cond)],
            ASK_GRADE: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_grade)],
            ASK_PHOTOS: [
                MessageHandler(filters.PHOTO, ask_photos),
                CommandHandler("done", ask_photos_done)
            ],
            ASK_START_BID: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_start_bid)],
            ASK_RESERVE: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_reserve)],
            ASK_BUYOUT: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_buyout)],
        },
        fallbacks=[CommandHandler("cancel", regcards_cancel)],
    )

    # --- Add handlers to the application ---
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("regbidder", regbidder_command))
    application.add_handler(CommandHandler("deregbidder", deregbidder_command))
    application.add_handler(regcards_conv_handler)
    application.add_handler(CommandHandler("viewqueue", viewqueue_command))
    application.add_handler(CommandHandler("startauction", startauction_command))
    application.add_handler(CommandHandler("set_mailing_fee", set_mailing_fee_command))
    application.add_handler(CommandHandler("set_meetup_info", set_meetup_info_command))
    application.add_handler(CommandHandler("ban", ban_command))
    application.add_handler(CommandHandler("unban", unban_command))
    
    # ... Other handlers for bidding, callbacks etc. would be added here

    # Run the bot until the user presses Ctrl-C
    logger.info("Bot is starting...")
    application.run_polling()

if __name__ == "__main__":
    main()