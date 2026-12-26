"""
TTS extension configuration
Controls whether TTS is enabled
"""

import os
from typing import Union
from app.service.chat.gemini_chat_service import GeminiChatService
from app.service.tts.native.tts_chat_service import TTSGeminiChatService


class TTSConfig:
    """TTS configuration management"""
    
    @staticmethod
    def is_tts_enabled() -> bool:
        """
        Check whether TTS is enabled
        Controlled by the ENABLE_TTS environment variable, default False
        """
        return os.getenv("ENABLE_TTS", "false").lower() in ("true", "1", "yes", "on")
    
    @staticmethod
    def get_chat_service(base_url: str, key_manager) -> Union[GeminiChatService, TTSGeminiChatService]:
        """
        Factory method: return the appropriate chat service according to the configuration
        """
        if TTSConfig.is_tts_enabled():
            return TTSGeminiChatService(base_url, key_manager)
        else:
            return GeminiChatService(base_url, key_manager)


# Convenience function
def create_chat_service(base_url: str, key_manager) -> Union[GeminiChatService, TTSGeminiChatService]:
    """Create a chat service instance"""
    return TTSConfig.get_chat_service(base_url, key_manager)
