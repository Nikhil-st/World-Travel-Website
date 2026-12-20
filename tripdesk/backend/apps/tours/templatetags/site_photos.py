from django import template

from apps.tours import photos

register = template.Library()


@register.simple_tag
def photo(photo_id, width=1200):
    """URL of a stock photo at the given width."""
    return photos.unsplash(photo_id, width)


@register.filter
def resized(url, width):
    """Same photo at another width, for srcset (non-Unsplash URLs are returned unchanged)."""
    return photos.resized(url, int(width))


@register.filter
def get_item(mapping, key):
    return mapping.get(key, "") if hasattr(mapping, "get") else ""
