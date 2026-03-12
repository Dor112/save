# -*- coding: utf-8 -*-
"""
Обход reCAPTCHA через 2captcha: получение токена и подстановка в страницу.
"""
from typing import Optional

from config import get_captcha_api_key
from rss_parser import get_sitekey


def solve_captcha_and_refresh(page, page_url: str, html: str) -> Optional[str]:
    """
    Решает reCAPTCHA через 2captcha, подставляет токен в страницу и возвращает новый HTML.
    """
    api_key = get_captcha_api_key()
    if not api_key:
        print("Ключ 2captcha не задан (config.ini или CAPTCHA_API_KEY / TWOCAPTCHA_API_KEY).")
        return None

    sitekey = get_sitekey(html)
    if not sitekey:
        print("Не удалось найти data-sitekey reCAPTCHA на странице.")
        return None

    try:
        from twocaptcha import TwoCaptcha
        solver = TwoCaptcha(api_key)
        result = solver.recaptcha(sitekey=sitekey, url=page_url)
        token = result.get("code")
        if not token:
            print("2captcha не вернул токен:", result)
            return None
    except Exception as e:
        print("Ошибка 2captcha:", e)
        return None

    page.evaluate(
        """
        (token) => {
            var textarea = document.querySelector('textarea[name="g-recaptcha-response"]');
            if (textarea) {
                textarea.innerHTML = token;
                textarea.value = token;
            }
            if (typeof ___grecaptcha_cfg !== 'undefined' && ___grecaptcha_cfg && ___grecaptcha_cfg.clients) {
                try {
                    var clients = Object.values(___grecaptcha_cfg.clients);
                    for (var i = 0; i < clients.length; i++) {
                        var c = clients[i];
                        if (c && c.callback) {
                            c.callback(token);
                            break;
                        }
                    }
                } catch (e) {}
            }
            var forms = document.querySelectorAll('form');
            for (var i = 0; i < forms.length; i++) {
                var form = forms[i];
                if (form.querySelector('[name="g-recaptcha-response"]')) {
                    form.submit();
                    return;
                }
            }
        }
        """,
        token,
    )

    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:
        pass
    try:
        page.wait_for_timeout(2000)
    except Exception:
        pass

    return page.content()
