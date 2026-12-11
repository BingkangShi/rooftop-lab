"""Compatibility entry points for the encrypted, persistent mail service."""

from .mail_delivery import queue_alert, smtp_status, send_pending

__all__ = ['queue_alert', 'smtp_status', 'send_pending']
