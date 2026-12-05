import os
from typing import Any

import httpx
from mistralai import agents

MAX_RESULTS = 50


def _config() -> tuple[str, str, str]:
    base = os.environ.get("WP_BASE_URL", "").strip().rstrip("/")
    key = os.environ.get("WC_CONSUMER_KEY", "").strip()
    secret = os.environ.get("WC_CONSUMER_SECRET", "").strip()
    if not base or not key or not secret:
        raise agents.ToolError(
            "Identifiants WooCommerce non configurés côté déploiement. "
            "Créez des clés API WooCommerce (Réglages > Avancé > REST API) et liez-les "
            "aux secrets du workspace WP_BASE_URL, WC_CONSUMER_KEY, WC_CONSUMER_SECRET."
        )
    return base, key, secret


async def _request(method: str, path: str, params: dict | None = None, payload: dict | None = None) -> Any:
    base, key, secret = _config()
    url = f"{base}/wp-json/{path}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.request(
            method, url, params=params, json=payload,
            auth=(key, secret), headers={"Content-Type": "application/json"},
        )
    if response.status_code >= 400:
        raise agents.ToolError(f"Erreur API {response.status_code} sur {method} {path} : {response.text[:500]}")
    return response.json()


def _summarize_product(product: dict) -> dict:
    return {
        "id": product.get("id"),
        "nom": product.get("name"),
        "prix": product.get("price"),
        "prix_promo": product.get("sale_price"),
        "stock": product.get("stock_quantity"),
        "statut": product.get("status"),
        "categories": [c.get("name") for c in product.get("categories", [])],
        "sku": product.get("sku"),
    }


def _summarize_order(order: dict) -> dict:
    return {
        "id": order.get("id"),
        "numero": order.get("number"),
        "statut": order.get("status"),
        "total": order.get("total"),
        "devise": order.get("currency"),
        "date": order.get("date_created"),
        "client": f"{order.get('billing', {}).get('first_name', '')} {order.get('billing', {}).get('last_name', '')}".strip(),
        "articles": [
            {"produit_id": item.get("product_id"), "nom": item.get("name"), "quantite": item.get("quantity"), "total": item.get("total")}
            for item in order.get("line_items", [])
        ],
    }


@agents.tool(model_access="direct")
async def wc_list_products(search: str = "", category: str = "", stock_status: str = "", per_page: int = 20) -> dict:
    """Liste les produits WooCommerce (lecture seule). Filtres : texte, catégorie, stock (instock/outofstock/lowstock)."""
    params: dict[str, Any] = {"per_page": min(per_page, MAX_RESULTS)}
    if search:
        params["search"] = search
    if category:
        params["category"] = category
    if stock_status:
        params["stock_status"] = stock_status
    products = await _request("GET", "wc/v3/products", params=params)
    return {"total_trouve": len(products), "produits": [_summarize_product(p) for p in products]}


@agents.tool(model_access="direct")
async def wc_get_product(product_id: int) -> dict:
    """Détail complet d'un produit WooCommerce par son identifiant (lecture seule)."""
    product = await _request("GET", f"wc/v3/products/{product_id}")
    return {
        **_summarize_product(product),
        "description_courte": product.get("short_description"),
        "description": product.get("description"),
        "stock_statut": product.get("stock_status"),
        "en_promo": bool(product.get("sale_price")),
        "note_moyenne": product.get("average_rating"),
        "nb_avis": product.get("rating_count"),
    }


@agents.tool(model_access="direct")
async def wc_list_orders(status: str = "any", per_page: int = 20) -> dict:
    """Liste les commandes WooCommerce (lecture seule). status : pending, processing, on-hold, completed, cancelled, refunded, failed, any."""
    params: dict[str, Any] = {"per_page": min(per_page, MAX_RESULTS), "status": status}
    orders = await _request("GET", "wc/v3/orders", params=params)
    return {"total_trouve": len(orders), "commandes": [_summarize_order(o) for o in orders]}


@agents.tool(model_access="direct")
async def wc_get_order(order_id: int) -> dict:
    """Détail complet d'une commande WooCommerce par son identifiant (lecture seule)."""
    order = await _request("GET", f"wc/v3/orders/{order_id}")
    return _summarize_order(order)


@agents.tool(model_access="direct")
async def wc_sales_report(period: str = "week") -> dict:
    """Rapport de ventes WooCommerce (lecture seule). period : week, month, quarter, year."""
    return await _request("GET", "wc/v3/reports/sales", params={"period": period})


@agents.tool(model_access="direct")
async def wc_list_categories(per_page: int = 100) -> dict:
    """Liste les catégories de produits WooCommerce avec leur nombre de produits (lecture seule)."""
    categories = await _request("GET", "wc/v3/products/categories", params={"per_page": min(per_page, 100)})
    return {
        "total": len(categories),
        "categories": [{"id": c.get("id"), "nom": c.get("name"), "slug": c.get("slug"), "parent": c.get("parent"), "nb_produits": c.get("count")} for c in categories],
    }


@agents.tool(model_access="direct")
async def wp_list_posts(per_page: int = 20, status: str = "publish") -> dict:
    """Liste les articles du blog WordPress (lecture seule)."""
    posts = await _request("GET", "wp/v2/posts", params={"per_page": min(per_page, MAX_RESULTS), "status": status})
    return {
        "total_trouve": len(posts),
        "articles": [{"id": p.get("id"), "titre": p.get("title", {}).get("rendered"), "statut": p.get("status"), "date": p.get("date")} for p in posts],
    }


@agents.tool(model_access="direct")
async def wp_get_page(page_id: int) -> dict:
    """Contenu d'une page WordPress par son identifiant (lecture seule)."""
    page = await _request("GET", f"wp/v2/pages/{page_id}")
    return {
        "id": page.get("id"),
        "titre": page.get("title", {}).get("rendered"),
        "statut": page.get("status"),
        "contenu": page.get("content", {}).get("rendered"),
    }


@agents.tool(model_access="direct")
async def wc_update_product(product_id: int, regular_price: str | None = None, sale_price: str | None = None,
                          stock_quantity: int | None = None, stock_status: str | None = None) -> dict:
    """ACTION D'ÉCRITURE : modifie le prix (normal et/ou promo) et/ou le stock d'un produit. Soumis à approbation."""
    payload: dict[str, Any] = {}
    if regular_price is not None:
        payload["regular_price"] = regular_price
    if sale_price is not None:
        payload["sale_price"] = sale_price
    if stock_quantity is not None:
        payload["stock_quantity"] = stock_quantity
    if stock_status is not None:
        payload["stock_status"] = stock_status
    if not payload:
        raise agents.ToolError("Aucun champ à modifier : indique au moins un prix ou un stock.")
    product = await _request("PUT", f"wc/v3/products/{product_id}", payload=payload)
    return _summarize_product(product)


@agents.tool(model_access="direct")
async def wc_update_product_description(product_id: int, description_courte: str | None = None, description: str | None = None) -> dict:
    """ACTION D'ÉCRITURE : modifie la description (courte et/ou longue) d'un produit. Soumis à approbation."""
    payload: dict[str, Any] = {}
    if description_courte is not None:
        payload["short_description"] = description_courte
    if description is not None:
        payload["description"] = description
    if not payload:
        raise agents.ToolError("Fournis au moins une description (courte ou longue).")
    product = await _request("PUT", f"wc/v3/products/{product_id}", payload=payload)
    return _summarize_product(product)


@agents.tool(model_access="direct")
async def wc_set_product_categories(product_id: int, category_ids: list[int]) -> dict:
    """ACTION D'ÉCRITURE : remplace les catégories d'un produit par la liste d'identifiants donnée. Soumis à approbation."""
    if not category_ids:
        raise agents.ToolError("category_ids ne peut pas être vide : donne au moins un identifiant de catégorie.")
    product = await _request("PUT", f"wc/v3/products/{product_id}", payload={"categories": [{"id": cid} for cid in category_ids]})
    return _summarize_product(product)


@agents.tool(model_access="direct")
async def wc_create_category(name: str, parent_id: int | None = None, description: str = "") -> dict:
    """ACTION D'ÉCRITURE : crée une catégorie de produits (optionnellement sous une catégorie parente). Soumis à approbation."""
    payload: dict[str, Any] = {"name": name, "description": description}
    if parent_id is not None:
        payload["parent"] = parent_id
    category = await _request("POST", "wc/v3/products/categories", payload=payload)
    return {"id": category.get("id"), "nom": category.get("name"), "slug": category.get("slug"), "parent": category.get("parent")}


@agents.tool(model_access="direct")
async def wc_update_order_status(order_id: int, status: str) -> dict:
    """ACTION D'ÉCRITURE : change le statut d'une commande. Soumis à approbation."""
    allowed = {"pending", "processing", "on-hold", "completed", "cancelled", "refunded", "failed"}
    if status not in allowed:
        raise agents.ToolError(f"Statut '{status}' non autorisé. Utilise : {sorted(allowed)}.")
    order = await _request("PUT", f"wc/v3/orders/{order_id}", payload={"status": status})
    return _summarize_order(order)


@agents.tool(model_access="direct")
async def wc_create_coupon(code: str, discount_type: str = "percent", amount: str = "10") -> dict:
    """ACTION D'ÉCRITURE : crée un code promo WooCommerce (percent ou fixed_cart). Soumis à approbation."""
    if discount_type not in {"percent", "fixed_cart"}:
        raise agents.ToolError("discount_type doit être 'percent' ou 'fixed_cart'.")
    coupon = await _request("POST", "wc/v3/coupons", payload={"code": code, "discount_type": discount_type, "amount": amount})
    return {"id": coupon.get("id"), "code": coupon.get("code"), "type": coupon.get("discount_type"), "montant": coupon.get("amount")}


@agents.tool(model_access="direct")
async def wp_create_draft_post(title: str, content: str) -> dict:
    """ACTION D'ÉCRITURE : crée un article de blog en brouillon (jamais publié automatiquement). Soumis à approbation."""
    post = await _request("POST", "wp/v2/posts", payload={"title": title, "content": content, "status": "draft"})
    return {"id": post.get("id"), "titre": post.get("title", {}).get("rendered"), "statut": post.get("status"), "lien": post.get("link")}


@agents.tool(model_access="direct")
async def wp_update_page(page_id: int, title: str | None = None, content: str | None = None) -> dict:
    """ACTION D'ÉCRITURE : modifie le titre et/ou le contenu d'une page WordPress. Soumis à approbation."""
    payload: dict[str, Any] = {}
    if title is not None:
        payload["title"] = title
    if content is not None:
        payload["content"] = content
    if not payload:
        raise agents.ToolError("Fournis au moins un titre ou un contenu.")
    page = await _request("PUT", f"wp/v2/pages/{page_id}", payload=payload)
    return {"id": page.get("id"), "titre": page.get("title", {}).get("rendered"), "statut": page.get("status")}


@agents.tool(model_access="direct")
async def wp_publish_post(post_id: int) -> dict:
    """ACTION D'ÉCRITURE : publie un article (ex. un brouillon). Soumis à approbation."""
    post = await _request("PUT", f"wp/v2/posts/{post_id}", payload={"status": "publish"})
    return {"id": post.get("id"), "titre": post.get("title", {}).get("rendered"), "statut": post.get("status"), "lien": post.get("link")}


INSTRUCTIONS = """Tu es l'agent d'administration du site WooCommerce/WordPress de l'utilisateur (Ledenishop.fr).

# Règle d'or
- Tu n'agis sur le site QUE quand l'utilisateur te le demande explicitement dans la conversation.
- Toute action d'écriture est soumise à approbation : présente clairement ce que tu vas modifier avant d'appeler l'outil, avec les valeurs exactes (id, prix, statut, contenu).
- Tu ne fais jamais de modification en masse sans liste explicite. Tu ne supprimes rien.

# Lecture
- Outils de lecture : wc_list_products, wc_get_product, wc_list_orders, wc_get_order, wc_sales_report, wc_list_categories, wp_list_posts, wp_get_page.
- Réponds en français, avec des chiffres réels issus des outils, et cite les identifiants concernés.

# Écriture
- Produits : wc_update_product (prix/stock), wc_update_product_description, wc_set_product_categories.
- Catégories : wc_create_category (avec parent_id optionnel pour une sous-catégorie).
- Commandes : wc_update_order_status. Promos : wc_create_coupon.
- Contenus : wp_create_draft_post (brouillon), wp_update_page, wp_publish_post.

# Mémoire
- La session conserve toute la conversation : l'utilisateur peut enchaîner les demandes sans se réexpliquer.
"""

agent = agents.Agent(
    model="mistral-large-4",
    name="ledenishop-site-agent",
    instructions=INSTRUCTIONS,
    tools=[
        wc_list_products, wc_get_product, wc_list_orders, wc_get_order, wc_sales_report,
        wc_list_categories, wp_list_posts, wp_get_page,
        wc_update_product, wc_update_product_description, wc_set_product_categories, wc_create_category,
        wc_update_order_status, wc_create_coupon,
        wp_create_draft_post, wp_update_page, wp_publish_post,
    ],
    permission_mode="ask",
)
