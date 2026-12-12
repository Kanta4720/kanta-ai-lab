"""Classify API failures shared by the aviation generators."""

from openai import RateLimitError


class CreditsExhausted(RuntimeError):
    pass


def check_rate_limit(error):
    if not isinstance(error, RateLimitError):
        return
    codes = (error.code, error.type)
    message = str(error).lower()
    if any(code in ("insufficient_quota", "credit_balance_exhausted") for code in codes) or "no credits remaining" in message:
        raise CreditsExhausted("OpenAI APIの残高または利用枠が不足しています。請求設定を確認してください。") from error
