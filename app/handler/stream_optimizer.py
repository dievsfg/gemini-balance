
import asyncio
import math
from typing import Any, AsyncGenerator, Callable, List

from app.config.config import settings
from app.core.constants import (
    DEFAULT_STREAM_CHUNK_SIZE,
    DEFAULT_STREAM_LONG_TEXT_THRESHOLD,
    DEFAULT_STREAM_MAX_DELAY,
    DEFAULT_STREAM_MIN_DELAY,
    DEFAULT_STREAM_SHORT_TEXT_THRESHOLD,
)
from app.log.logger import get_gemini_logger, get_openai_logger

logger_openai = get_openai_logger()
logger_gemini = get_gemini_logger()


class StreamOptimizer:
    """Stream output optimizer

    Provides stream output optimizations, including smart delay adjustment and chunked output of long text.
    """

    def __init__(
        self,
        logger=None,
        min_delay: float = DEFAULT_STREAM_MIN_DELAY,
        max_delay: float = DEFAULT_STREAM_MAX_DELAY,
        short_text_threshold: int = DEFAULT_STREAM_SHORT_TEXT_THRESHOLD,
        long_text_threshold: int = DEFAULT_STREAM_LONG_TEXT_THRESHOLD,
        chunk_size: int = DEFAULT_STREAM_CHUNK_SIZE,
    ):
        """Initialize the stream output optimizer

        Args:
            logger: logger
            min_delay: minimum delay (seconds)
            max_delay: maximum delay (seconds)
            short_text_threshold: short text threshold (characters)
            long_text_threshold: long text threshold (characters)
            chunk_size: chunk size for long text (characters)
        """
        self.logger = logger
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.short_text_threshold = short_text_threshold
        self.long_text_threshold = long_text_threshold
        self.chunk_size = chunk_size

    def calculate_delay(self, text_length: int) -> float:
        """Calculate the delay based on text length

        Args:
            text_length: text length

        Returns:
            delay (seconds)
        """
        if text_length <= self.short_text_threshold:
            # Short text uses a longer delay
            return self.max_delay
        elif text_length >= self.long_text_threshold:
            # Long text uses a shorter delay
            return self.min_delay
        else:
            # Medium-length text uses linear interpolation to calculate the delay
            # Use a logarithmic function to make delay changes smoother
            ratio = math.log(text_length / self.short_text_threshold) / math.log(
                self.long_text_threshold / self.short_text_threshold
            )
            return self.max_delay - ratio * (self.max_delay - self.min_delay)

    def split_text_into_chunks(self, text: str) -> List[str]:
        """Split text into small chunks

        Args:
            text: text to split

        Returns:
            list of text chunks
        """
        return [
            text[i : i + self.chunk_size] for i in range(0, len(text), self.chunk_size)
        ]

    async def optimize_stream_output(
        self,
        text: str,
        create_response_chunk: Callable[[str], Any],
        format_chunk: Callable[[Any], str],
    ) -> AsyncGenerator[str, None]:
        """Optimize stream output

        Args:
            text: text to output
            create_response_chunk: function that creates a response chunk; takes text and returns the chunk
            format_chunk: function that formats a response chunk; takes the chunk and returns the formatted string

        Returns:
            async generator yielding formatted response chunks
        """
        if not text:
            return

        # Calculate the smart delay
        delay = self.calculate_delay(len(text))

        # Choose the output method based on text length
        if len(text) >= self.long_text_threshold:
            # Long text: output in chunks
            chunks = self.split_text_into_chunks(text)
            for chunk_text in chunks:
                chunk_response = create_response_chunk(chunk_text)
                yield format_chunk(chunk_response)
                await asyncio.sleep(delay)
        else:
            # Short text: output character by character
            for char in text:
                char_chunk = create_response_chunk(char)
                yield format_chunk(char_chunk)
                await asyncio.sleep(delay)


# Create a default optimizer instance that can be imported directly
openai_optimizer = StreamOptimizer(
    logger=logger_openai,
    min_delay=settings.STREAM_MIN_DELAY,
    max_delay=settings.STREAM_MAX_DELAY,
    short_text_threshold=settings.STREAM_SHORT_TEXT_THRESHOLD,
    long_text_threshold=settings.STREAM_LONG_TEXT_THRESHOLD,
    chunk_size=settings.STREAM_CHUNK_SIZE,
)

gemini_optimizer = StreamOptimizer(
    logger=logger_gemini,
    min_delay=settings.STREAM_MIN_DELAY,
    max_delay=settings.STREAM_MAX_DELAY,
    short_text_threshold=settings.STREAM_SHORT_TEXT_THRESHOLD,
    long_text_threshold=settings.STREAM_LONG_TEXT_THRESHOLD,
    chunk_size=settings.STREAM_CHUNK_SIZE,
)
