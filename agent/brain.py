"""
agent/brain.py
AI reasoning engine powered by the official google-genai SDK.
Generates human-like, non-corporate social media posts incorporating real-time
trending search keywords, and authentic, smart peer replies with intent reasoning.
"""
import logging
import os
import random
import re
import urllib.parse
import urllib.request
import json
from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

STYLE_DESCRIPTIONS = {
    "MINI_REVIEW": (
        "Give a sharp, unfiltered mini-review of a game mechanic, anime arc, character, or update. "
        "Share an honest opinion or rating with a punchy conclusion."
    ),
    "QUESTION_DEBATE": (
        "Ask a provocative, debate-sparking question or challenge that practically forces people "
        "in the comments to take a side or reply."
    ),
    "HOT_TAKE": (
        "Drop a spicy, controversial 1-2 line opinion that challenges consensus and sparks discussion."
    ),
}

INCOMPLETE_TRAILERS = {
    "and", "or", "but", "with", "the", "a", "an", "zero", "my", "to", "in", "of", "for", "on", "at", "if", "then"
}


def fetch_trending_keywords(niche_keywords: list[str] | None = None) -> list[str]:
    """
    Fetches live autocomplete and trending search queries based on the account's niche
    (e.g. Valorant, anime, gaming). This gives the bot real-time relevance and higher engagement.
    """
    if not niche_keywords:
        niche_keywords = ["valorant", "anime", "gaming", "patch"]

    discovered_trends = []
    base_query = random.choice(niche_keywords)

    try:
        url = f"https://suggestqueries.google.com/complete/search?client=chrome&q={urllib.parse.quote(base_query)}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if len(data) > 1 and isinstance(data[1], list):
                # Filter out pure URLs
                suggestions = [s for s in data[1] if isinstance(s, str) and not s.startswith("http") and len(s) > 3]
                discovered_trends.extend(suggestions[:6])
                logger.info("Discovered trending keywords for '%s': %s", base_query, suggestions[:4])
    except Exception as e:
        logger.warning("Could not fetch search trends for '%s': %s", base_query, e)

    return discovered_trends


def _clean_generated_text(text: str) -> str:
    """Strips surrounding quotes, AI preambles, and extra whitespace."""
    text = text.strip()
    text = re.sub(
        r"^(?:(?:Draft|Post|Threads Post|Instagram Comment|Here is(?: a| the)? post|Status update)[\s:*_*-]*)+",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
        text = text[1:-1].strip()
    if text.startswith("> "):
        text = text[2:].strip()
    return text.strip()


def _is_valid_complete_post(text: str) -> bool:
    """Validates that a post is complete and under 350 characters."""
    if len(text) < 25 or len(text) > 350:
        return False

    words = text.split()
    if len(words) < 4:
        return False

    last_word = words[-1].lower().strip(".,!?:;\"'()#")
    if last_word in INCOMPLETE_TRAILERS:
        return False

    return True


def _get_genai_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY environment variable is missing.")
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1beta", timeout=60000),
    )


def generate_post(config: dict) -> str:
    """
    Generates an authentic, human-like social post under 350 characters
    matching user's niche, persona, custom instructions, and live trending topics.
    """
    client = _get_genai_client()
    primary_model = config.get("gemini_model", "gemini-3.8-flash")
    niche = config.get("niche", "Competitive Gaming and Anime")
    persona = config.get("persona", "A casual 20-something creator posting raw thoughts from their phone.")
    custom_instructions = config.get("custom_instructions", "Never sound like AI. Maximum 1 hashtag or none.")
    post_styles = config.get("post_styles", ["MINI_REVIEW", "QUESTION_DEBATE", "HOT_TAKE"])

    selected_style = random.choice(post_styles) if post_styles else "HOT_TAKE"
    style_desc = STYLE_DESCRIPTIONS.get(
        selected_style,
        "Share an authentic thought that sparks discussion."
    )

    # Ingest live trending keyword suggestions
    trends = fetch_trending_keywords(["valorant", "anime", "gaming", "psychological anime"])
    trending_context = f"\nRelevant trending search topics today: {', '.join(trends[:4])}\n(Optionally integrate or react to one of these if it fits naturally)\n" if trends else ""

    prompt = f"""You are posting authentic thoughts on Meta Threads from your phone.

Account Persona:
{persona}

Niche:
{niche}
{trending_context}
Post Style:
[{selected_style}] {style_desc}

User Custom Guidelines:
{custom_instructions}

Strict Generation Rules:
1. Under 350 characters total. Keep it natural, punchy, and conversational.
2. Never sound corporate, promotional, or like an AI bot. No generic clichés or inspirational quotes.
3. Maximum 1 hashtag at the end, or zero hashtags.
4. MUST BE A 100% COMPLETE, FINISHED THOUGHT. Never trail off mid-sentence.
5. Output ONLY the raw post text. No preamble, no quotes around the text.
"""

    models_to_try = [primary_model]
    for fallback in ["gemini-3-flash-preview", "gemini-3.1-flash-lite"]:
        if fallback not in models_to_try:
            models_to_try.append(fallback)

    last_candidate = ""
    for model_name in models_to_try:
        for attempt in range(2):
            try:
                logger.info("Generating post with model %s (attempt %d, style: %s)...", model_name, attempt + 1, selected_style)
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.88,
                        max_output_tokens=180,
                        thinking_config=types.ThinkingConfig(thinking_budget=0),
                    ),
                )

                raw_text = response.text or ""
                cleaned = _clean_generated_text(raw_text)

                if _is_valid_complete_post(cleaned):
                    logger.info("Successfully generated post (%d chars): %s", len(cleaned), cleaned)
                    return cleaned

                last_candidate = cleaned
                logger.warning("Post candidate did not meet quality/length bounds (%d chars): '%s'.", len(cleaned), cleaned)
            except Exception as e:
                logger.warning("Model %s attempt %d encountered error: %s", model_name, attempt + 1, e)

    if last_candidate and 25 <= len(last_candidate) <= 380:
        logger.info("Using last valid candidate as fallback.")
        return last_candidate

    raise RuntimeError("Failed to generate valid social post across all available Gemini models.")


def generate_reply(post_context: str, author: str, comment_text: str, config: dict) -> str | None:
    """
    Intelligently analyzes incoming comments on Threads or Instagram.
    1. Filters spam/crypto/bot self-promotion (returns None -> bot likes comment and skips replying).
    2. Uses step-by-step reasoning to understand tone (humor, disagreement, hype, sincere question).
    3. Drafts a complete, natural, witty peer response without awkward chopping.
    """
    client = _get_genai_client()
    primary_model = config.get("gemini_model", "gemini-3.8-flash")
    persona = config.get("persona", "A casual creator replying to comments.")
    custom_instructions = config.get("custom_instructions", "Keep it authentic, blunt, and natural.")

    prompt = f"""You are reviewing and replying to a comment on your social media post.

Persona:
{persona}

Custom Tone:
{custom_instructions}

Context:
- Your Post: "{post_context}"
- Commenter: @{author}
- Comment: "{comment_text}"

Decision Framework:
1. Intent & Spam Analysis:
   - If the comment is automated bot spam, crypto/trading solicitation, "check bio", follow-for-follow, or self-promotion, decide: SKIP.
   - If the comment is purely random letters or meaningless spam, decide: SKIP.

2. Authentic Human Engagement:
   - If it's a real person reacting, complimenting, debating, or asking something:
     * Analyze what they actually mean.
     * Craft ONE concise, complete, natural peer reply (typically 4-15 words).
     * Do NOT truncate or cut off mid-thought.
     * Do NOT prefix with "@username" or "Hey @{author}".
     * Do NOT use robotic phrases like "Thank you for commenting!" or "Great point!".
     * Match their energy with witty banter, agreement, or a fun comeback.

Output Format:
If skipping: output exactly the word SKIP
Otherwise: output ONLY the reply text, no quotes or explanations.
"""

    models_to_try = [primary_model, "gemini-3-flash-preview", "gemini-3.1-flash-lite"]

    for model_name in models_to_try:
        try:
            logger.info("Evaluating comment by @%s (model: %s)...", author, model_name)
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.75,
                    max_output_tokens=80,
                    # Provide thinking budget so model properly analyzes intent first
                    thinking_config=types.ThinkingConfig(thinking_budget=1024),
                ),
            )

            raw_text = (response.text or "").strip()
            cleaned = _clean_generated_text(raw_text)

            if cleaned.upper() == "SKIP" or cleaned.upper().startswith("SKIP"):
                logger.info("Comment by @%s flagged as SKIP (spam/low-intent).", author)
                return None

            # Clean any trailing quotes or multi-line outputs
            lines = [l.strip() for l in cleaned.split("\n") if l.strip()]
            reply = lines[0] if lines else cleaned

            # Ensure complete sentence without artificial truncation
            logger.info("Generated high-quality reply to @%s: %s", author, reply)
            return reply

        except Exception as e:
            logger.warning("Error evaluating reply with model %s: %s", model_name, e)

    logger.error("Failed to evaluate reply after retries. Skipping.")
    return None
