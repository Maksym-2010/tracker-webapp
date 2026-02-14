# scrapers.py
import asyncio
import urllib.parse
import os
import time
from playwright.async_api import async_playwright

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
if not os.path.exists(CHROME_PATH):
    CHROME_PATH = r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"


async def check_ebay(query, min_price=None, max_price=None):
    results = []

    if ',' in query and '(' not in query:
        brands = [b.strip() for b in query.split(',')]
        query = f"({','.join(brands)})"

    base_url = "https://www.ebay.com/sch/i.html"
    cache_buster = int(time.time())

    # У файлі scrapers.py всередині функції check_ebay:

    params = {
        '_nkw': query,
        '_sop': 10,
        '_ipg': 15,  # Ліміт 15 товарів
        'LH_PrefLoc': 2,
        '_dmd': 1,
        '_cb': cache_buster
    }

    # ВИПРАВЛЕНО: Додаємо min_price, тільки якщо він не None і не пустий
    if min_price is not None and min_price != "":
        params['_udlo'] = min_price

    # ВИПРАВЛЕНО: Додаємо max_price, тільки якщо він не None і не пустий
    if max_price is not None and max_price != "":
        params['_udhi'] = max_price

    url = f"{base_url}?{urllib.parse.urlencode(params)}"

    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=CHROME_PATH, headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={'width': 1920, 'height': 1080}  # Збільшений екран для кращого завантаження
        )
        page = await context.new_page()

        try:
            print(f"      🌐 [EBAY] Відкриваю: {url}")
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)

            # --- ТРЮК ЗІ СКРОЛОМ ДЛЯ ЗАВАНТАЖЕННЯ ФОТО ---
            # Прокручуємо сторінку вниз на 2000 пікселів, щоб "розбудити" картинки
            await page.mouse.wheel(0, 2000)
            await asyncio.sleep(3)  # Чекаємо, поки картинки підвантажаться

            try:
                await page.wait_for_selector('.s-item, .s-card', timeout=15000)
            except:
                return []

            items = await page.evaluate('''() => {
                const data = [];
                const nodes = document.querySelectorAll('.srp-results .s-item, .srp-results .s-card');

                for (let i = 0; i < nodes.length; i++) {
                    if (data.length >= 15) break; 

                    const item = nodes[i];
                    const titleEl = item.querySelector('.s-item__title, .s-card__title');
                    const linkEl = item.querySelector('a.s-item__link, a.s-card__link');
                    const priceEl = item.querySelector('.s-item__price, .s-card__price');

                    // ВИПРАВЛЕНО: Більш широкий пошук картинки
                    const imgEl = item.querySelector('img.s-card__image, .s-item__image img, .s-item__image-wrapper img, img');

                    if (titleEl && linkEl && priceEl) {
                        let title = titleEl.innerText.replace(/NEW LISTING/gi, '').trim();
                        if (title.toLowerCase().includes("shop on ebay") || title.length < 5) continue;

                        const link = linkEl.href.split('?')[0];

                        // ВИПРАВЛЕНО: Перевірка всіх атрибутів зображення
                        let image = "";
                        if (imgEl) {
                            image = imgEl.src || 
                                    imgEl.getAttribute('data-src') || 
                                    imgEl.getAttribute('data-delayed-url') || 
                                    imgEl.getAttribute('src') || "";

                            // Якщо це пуста "заглушка" eBay (gif), пробуємо знайти іншу картинку
                            if (image.includes('s-l1600.gif') || !image.startsWith('http')) {
                                image = imgEl.getAttribute('data-src') || "";
                            }
                        }

                        const allAttributes = Array.from(item.querySelectorAll('.s-card__attribute-row, .s-item__location'));
                        const locRow = allAttributes.find(row => row.innerText.includes('Located in') || row.innerText.includes('from'));
                        let location = locRow ? locRow.innerText.trim() : "📍 Worldwide";

                        let id = item.getAttribute('data-listingid') || link.match(/itm\/(\d+)/)?.[1] || link;

                        data.push({
                            title: title,
                            price: priceEl.innerText.trim(),
                            link: link,
                            image: image,
                            location: location.replace('Located in ', '📍 '),
                            id: id,
                            platform: 'eBay'
                        });
                    }
                }
                return data;
            }''')

            unique_items = []
            seen_ids = set()
            for i in items:
                if i['id'] not in seen_ids:
                    unique_items.append(i)
                    seen_ids.add(i['id'])

            print(f"      ✅ [EBAY] Знайдено {len(unique_items)} товарів з фото.")
            results = unique_items

        except Exception as e:
            print(f"      🔥 [EBAY] Помилка: {e}")
        finally:
            await browser.close()

    return results