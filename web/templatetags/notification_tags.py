from django import template

from modules.notifications.service import unread_count


register = template.Library()
register.simple_tag(unread_count)
