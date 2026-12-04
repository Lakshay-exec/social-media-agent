"""
agent/brain.py
AI reasoning engine powered by the official google-genai SDK.
Generates human-like, non-corporate social media posts incorporating real-time
multi-source trending research, and authentic peer replies with intent reasoning.
"""
import logging
import os
import random
import re
from google import genai
from google.genai import types

from agent.trending import get_trending_research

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
    "TREND_REACTION": (
        "React spontaneously to something buzzing right now in gaming, anime, or culture with a relatable take."
    ),
}

INCOMPLETE_TRAILERS = {
    "and", "or", "but", "with", "the", "a", "an", "zero", "my", "to", "in", "of", "for", "on", "at", "if", "then"
}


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
        http_options=types.HttpOptions(api_version="v1beta", timeout=15000),
    )


def _build_gen_config(model_name: str, temperature: float, max_output_tokens: int) -> types.GenerateContentConfig:
    """Builds GenerateContentConfig, omitting thinking_budget for models that reject it."""
    kwargs = {"temperature": temperature, "max_output_tokens": max_output_tokens}
    if "3.5" not in model_name:
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
    return types.GenerateContentConfig(**kwargs)


def _run_post_generation(prompt: str, config: dict, label: str) -> str:
    """Shared Gemini generation + validation loop for Threads posts."""
    client = _get_genai_client()
    primary_model = config.get("gemini_model", "gemini-3.1-flash-lite")

    models_to_try = [primary_model]
    for fallback in ["gemini-3.1-flash-lite", "gemini-3-flash-preview", "gemini-3.5-flash-lite"]:
        if fallback not in models_to_try:
            models_to_try.append(fallback)

    last_candidate = ""
    for model_name in models_to_try:
        for attempt in range(2):
            try:
                logger.info("Generating %s with model %s (attempt %d)...", label, model_name, attempt + 1)
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=_build_gen_config(model_name, temperature=0.85, max_output_tokens=180),
                )

                raw_text = response.text or ""
                cleaned = _clean_generated_text(raw_text)

                if _is_valid_complete_post(cleaned):
                    logger.info("Successfully generated %s (%d chars): %s", label, len(cleaned), cleaned)
                    return cleaned

                last_candidate = cleaned
                logger.warning("Post candidate did not meet quality/length bounds (%d chars): '%s'.", len(cleaned), cleaned)
            except Exception as e:
                logger.warning("Model %s attempt %d encountered error: %s", model_name, attempt + 1, e)

    if last_candidate and 25 <= len(last_candidate) <= 380:
        logger.info("Using last valid candidate as fallback.")
        return last_candidate

    raise RuntimeError(f"Failed to generate valid {label} across all available Gemini models.")


def generate_post(config: dict) -> str:
    """
    Generates an authentic, human-like social post under 350 characters
    matching user's niche, persona, custom instructions, and multi-source trending research.
    """
    niche = config.get("niche", "Competitive Gaming, Valorant, and Dark Psychological Anime")
    persona = config.get("persona", "A casual 20-something creator posting raw thoughts from their phone.")
    custom_instructions = config.get("custom_instructions", "Never sound like AI. Maximum 1 hashtag or none.")
    post_styles = config.get("post_styles", ["MINI_REVIEW", "QUESTION_DEBATE", "HOT_TAKE", "TREND_REACTION"])

    selected_style = random.choice(post_styles) if post_styles else "HOT_TAKE"
    style_desc = STYLE_DESCRIPTIONS.get(
        selected_style,
        "Share an authentic thought that sparks discussion."
    )

    research_data = get_trending_research(config)
    trending_context = ""
    if research_data.get("prompt_summary"):
        trending_context = f"""
LIVE RESEARCH & CURRENT TRENDING TOPICS TODAY:
{research_data['prompt_summary']}
* Tip: Weave in, react to, or debate one of these live trending topics to maximize viral reach on Threads!
"""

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
1. Under 350 characters total. Keep it natural, punchy, and conversational (lowercase is fine).
2. Never sound corporate, promotional, or like an AI bot. No generic clichés or inspirational quotes.
3. Maximum 1 hashtag at the end, or zero hashtags.
4. MUST BE A 100% COMPLETE, FINISHED THOUGHT. Never trail off mid-sentence.
5. Output ONLY the raw post text. No preamble, no quotes around the text.
"""
    return _run_post_generation(prompt, config, f"post ({selected_style})")


def generate_gaming_update_post(config: dict, update_item: dict) -> str:
    """
    Generates an engaging Threads reaction/news caption for a live gaming update
    to pair with its attached image.
    """
    persona = config.get("persona", "A 20-year-old gamer posting raw, casual thoughts from their phone.")
    custom_instructions = config.get("custom_instructions", "Use natural phrasing and occasional lowercase.")
    title = update_item.get("title", "")
    summary = update_item.get("summary", "")
    source = update_item.get("source", "Gaming News")

    prompt = f"""You are posting a real-time gaming update with an attached image on Meta Threads.

Account Persona:
{persona}

User Custom Guidelines:
{custom_instructions}

Gaming Update Details ({source}):
- Headline: {title}
- Summary: {summary}

Task:
Write a punchy, natural Threads caption reacting to this gaming update (an image will be attached automatically).
Rules:
1. Share the key news/update cleanly in your own casual gamer voice, then add a quick take or ask a question to spark replies.
2. Under 320 characters total. Keep it natural, lowercase-friendly, and non-robotic.
3. Do NOT include any URLs or "link in bio" or "read more".
4. Do NOT start with "Breaking:" or "News alert:".
5. Maximum 1 hashtag at the end, or zero hashtags.
6. MUST BE A 100% COMPLETE, FINISHED THOUGHT. Output ONLY the raw caption text.
"""
    return _run_post_generation(prompt, config, "gaming update post")


def generate_reply(post_context: str, author: str, comment_text: str, config: dict) -> str | None:
    """
    Intelligently analyzes incoming comments on Threads or Instagram.
    1. Filters spam/crypto/bot self-promotion (returns None -> bot likes comment and skips replying).
    2. Uses step-by-step reasoning to understand tone (humor, disagreement, hype, sincere question).
    3. Drafts a complete, natural, witty peer response without awkward chopping.
    """
    client = _get_genai_client()
    primary_model = config.get("gemini_model", "gemini-3.5-flash-lite")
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

    models_to_try = [primary_model]
    for fallback in ["gemini-3.1-flash-lite", "gemini-3-flash-preview", "gemini-3.5-flash-lite"]:
        if fallback not in models_to_try:
            models_to_try.append(fallback)

    for model_name in models_to_try:
        for attempt in range(2):
            try:
                logger.info("Evaluating comment by @%s (model: %s, attempt %d)...", author, model_name, attempt + 1)
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=_build_gen_config(model_name, temperature=0.75, max_output_tokens=80),
                )

                raw_text = (response.text or "").strip()
                cleaned = _clean_generated_text(raw_text)

                if cleaned.upper() == "SKIP" or cleaned.upper().startswith("SKIP"):
                    logger.info("Comment by @%s flagged as SKIP (spam/low-intent).", author)
                    return ""

                lines = [l.strip() for l in cleaned.split("\n") if l.strip()]
                reply = lines[0] if lines else cleaned

                logger.info("Generated high-quality reply to @%s: %s", author, reply)
                return reply

            except Exception as e:
                logger.warning("Error evaluating reply with model %s (attempt %d): %s", model_name, attempt + 1, e)

    logger.error("Failed to evaluate reply after retries; leaving comment unprocessed for next scan.")
    return None
