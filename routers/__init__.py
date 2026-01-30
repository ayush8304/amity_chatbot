# from fastapi import APIRouter
# from routes.chat import v1_router
# from routes.load_test import load_test_router



# router = APIRouter(include_in_schema=True)

# router.include_router(v1_router)
# router.include_router(load_test_router)




# app/routers/__init__.py
"""
API Routers for UniBot

This package contains all API endpoint routers:
- chat: Chat message and conversation endpoints
- students: Student information and management endpoints
"""

from . import chat, nsfw_responses

__all__ = ["chat", "nsfw_responses"]
