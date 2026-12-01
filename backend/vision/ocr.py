"""
JARVIS OMEGA - OCR Engine
Text extraction from screenshots using Tesseract, PaddleOCR, or cloud APIs
"""

import asyncio
import base64
import json
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional, Union
from PIL import Image
import io

try:
    import pytesseract
    TESSERACT_AVAILABLE = True
except ImportError:
    TESSERACT_AVAILABLE = False

try:
    from paddleocr import PaddleOCR
    PADDLEOCR_AVAILABLE = True
except ImportError:
    PADDLEOCR_AVAILABLE = False


class OCREngineType(str, Enum):
    """OCR engine types"""
    TESSERACT = "tesseract"
    PADDLEOCR = "paddleocr"
    GOOGLE_VISION = "google_vision"
    AWS_TEXTRACT = "aws_textract"
    AZURE_VISION = "azure_vision"


@dataclass
class OCRConfig:
    """OCR configuration"""
    engine: OCREngineType = OCREngineType.TESSERACT
    language: str = "eng"  # Tesseract language codes (eng, hin, chi_sim, etc.)
    languages: list[str] = field(default_factory=lambda: ["eng"])
    # Tesseract options
    tesseract_path: str = ""  # Path to tesseract executable
    tesseract_config: str = "--oem 3 --psm 6"
    # PaddleOCR options
    paddle_use_angle_cls: bool = True
    paddle_lang: str = "en"
    # Cloud options
    google_credentials_path: str = ""
    aws_access_key: str = ""
    aws_secret_key: str = ""
    aws_region: str = "us-east-1"
    azure_endpoint: str = ""
    azure_key: str = ""


@dataclass
class OCRResult:
    """OCR result"""
    text: str
    confidence: float
    blocks: list[dict] = field(default_factory=list)  # Detailed block info
    lines: list[dict] = field(default_factory=list)
    words: list[dict] = field(default_factory=list)
    language: str = ""
    processing_time: float = 0.0
    engine: str = ""
    image_size: tuple[int, int] = (0, 0)
    error: Optional[str] = None


@dataclass
class TextBlock:
    """Text block with position"""
    text: str
    confidence: float
    bbox: tuple[int, int, int, int]  # x, y, width, height
    lines: list[dict] = field(default_factory=list)


class OCREngine:
    """
    Multi-engine OCR with fallback support.
    Supports Tesseract, PaddleOCR, and cloud APIs.
    """

    def __init__(self, config: OCRConfig = None):
        self.config = config or OCRConfig()
        self._paddle_ocr = None
        self._initialize_engines()

    def _initialize_engines(self):
        """Initialize OCR engines"""
        if self.config.engine == OCREngineType.PADDLEOCR and PADDLEOCR_AVAILABLE:
            try:
                self._paddle_ocr = PaddleOCR(
                    use_angle_cls=self.config.paddle_use_angle_cls,
                    lang=self.config.paddle_lang,
                    show_log=False,
                )
            except Exception:
                self._paddle_ocr = None

    async def extract_text(
        self,
        image: Union[str, Path, bytes, Image.Image],
        language: str = None,
        detail: int = 1,  # 0: text only, 1: with positions, 2: full detail
    ) -> OCRResult:
        """
        Extract text from image.

        Args:
            image: Image path, bytes, or PIL Image
            language: Override language
            detail: Level of detail in result

        Returns:
            OCRResult with extracted text and metadata
        """
        start_time = time.time()

        # Load image
        pil_image = self._load_image(image)
        if not pil_image:
            return OCRResult(
                text="",
                confidence=0,
                error="Failed to load image",
                processing_time=time.time() - start_time,
            )

        # Select engine
        engine = self.config.engine
        if engine == OCREngineType.TESSERACT:
            result = await self._extract_tesseract(pil_image, language, detail)
        elif engine == OCREngineType.PADDLEOCR:
            result = await self._extract_paddleocr(pil_image, language, detail)
        elif engine == OCREngineType.GOOGLE_VISION:
            result = await self._extract_google_vision(pil_image, language, detail)
        elif engine == OCREngineType.AWS_TEXTRACT:
            result = await self._extract_aws_textract(pil_image, language, detail)
        elif engine == OCREngineType.AZURE_VISION:
            result = await self._extract_azure_vision(pil_image, language, detail)
        else:
            # Try engines in order of preference
            for eng in [OCREngineType.TESSERACT, OCREngineType.PADDLEOCR]:
                try:
                    if eng == OCREngineType.TESSERACT:
                        result = await self._extract_tesseract(pil_image, language, detail)
                    elif eng == OCREngineType.PADDLEOCR:
                        result = await self._extract_paddleocr(pil_image, language, detail)
                    if result.text:
                        break
                except Exception:
                    continue
            else:
                return OCRResult(
                    text="",
                    confidence=0,
                    error="All OCR engines failed",
                    processing_time=time.time() - start_time,
                )

        result.processing_time = time.time() - start_time
        result.image_size = pil_image.size
        return result

    def _load_image(self, image: Union[str, Path, bytes, Image.Image]) -> Optional[Image.Image]:
        """Load image from various sources"""
        try:
            if isinstance(image, Image.Image):
                return image
            elif isinstance(image, (str, Path)):
                return Image.open(image)
            elif isinstance(image, bytes):
                return Image.open(io.BytesIO(image))
        except Exception:
            pass
        return None

    async def _extract_tesseract(
        self,
        image: Image.Image,
        language: str = None,
        detail: int = 1,
    ) -> OCRResult:
        """Extract text using Tesseract"""
        if not TESSERACT_AVAILABLE:
            raise RuntimeError("Tesseract not available. Install: pip install pytesseract")

        lang = language or self.config.language
        if isinstance(self.config.languages, list):
            lang = "+".join(self.config.languages)

        config = self.config.tesseract_config
        if self.config.tesseract_path:
            pytesseract.pytesseract.tesseract_cmd = self.config.tesseract_path

        # Run in thread pool
        loop = asyncio.get_event_loop()

        if detail == 0:
            text = await loop.run_in_executor(
                None,
                lambda: pytesseract.image_to_string(image, lang=lang, config=config)
            )
            return OCRResult(
                text=text.strip(),
                confidence=0.8,  # Tesseract doesn't give confidence easily with simple call
                engine="tesseract",
                language=lang,
            )

        # Get detailed data
        data = await loop.run_in_executor(
            None,
            lambda: pytesseract.image_to_data(image, lang=lang, config=config, output_type=pytesseract.Output.DICT)
        )

        # Parse results
        text_parts = []
        confidences = []
        blocks = []

        for i in range(len(data['text'])):
            if data['text'][i].strip():
                text_parts.append(data['text'][i])
                confidences.append(data['conf'][i] if data['conf'][i] > 0 else 50)

                blocks.append({
                    "text": data['text'][i],
                    "confidence": data['conf'][i] / 100.0,
                    "bbox": (data['left'][i], data['top'][i], data['width'][i], data['height'][i]),
                    "block_num": data['block_num'][i],
                    "par_num": data['par_num'][i],
                    "line_num": data['line_num'][i],
                    "word_num": data['word_num'][i],
                })

        full_text = " ".join(text_parts)
        avg_confidence = sum(confidences) / len(confidences) / 100.0 if confidences else 0

        return OCRResult(
            text=full_text,
            confidence=avg_confidence,
            blocks=blocks,
            engine="tesseract",
            language=lang,
        )

    async def _extract_paddleocr(
        self,
        image: Image.Image,
        language: str = None,
        detail: int = 1,
    ) -> OCRResult:
        """Extract text using PaddleOCR"""
        if not PADDLEOCR_AVAILABLE or not self._paddle_ocr:
            raise RuntimeError("PaddleOCR not available. Install: pip install paddleocr")

        # Convert PIL to numpy for PaddleOCR
        import numpy as np
        img_array = np.array(image)

        # Run in thread pool
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: self._paddle_ocr.ocr(img_array, cls=True)
        )

        # Parse results
        text_parts = []
        confidences = []
        blocks = []

        if result and result[0]:
            for line in result[0]:
                bbox_points = line[0]  # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
                text_info = line[1]  # (text, confidence)

                text = text_info[0]
                confidence = text_info[1]

                # Calculate bbox from points
                xs = [p[0] for p in bbox_points]
                ys = [p[1] for p in bbox_points]
                x, y = min(xs), min(ys)
                w, h = max(xs) - x, max(ys) - y

                text_parts.append(text)
                confidences.append(confidence)
                blocks.append({
                    "text": text,
                    "confidence": confidence,
                    "bbox": (int(x), int(y), int(w), int(h)),
                })

        full_text = "\n".join(text_parts)
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0

        return OCRResult(
            text=full_text,
            confidence=avg_confidence,
            blocks=blocks,
            engine="paddleocr",
            language=language or self.config.paddle_lang,
        )

    async def _extract_google_vision(
        self,
        image: Image.Image,
        language: str = None,
        detail: int = 1,
    ) -> OCRResult:
        """Extract text using Google Cloud Vision"""
        try:
            from google.cloud import vision
        except ImportError:
            raise RuntimeError("Google Cloud Vision not available. Install: pip install google-cloud-vision")

        # Convert image to bytes
        img_byte_arr = io.BytesIO()
        image.save(img_byte_arr, format='PNG')
        content = img_byte_arr.getvalue()

        # Initialize client
        if self.config.google_credentials_path:
            client = vision.ImageAnnotatorClient.from_service_account_json(
                self.config.google_credentials_path
            )
        else:
            client = vision.ImageAnnotatorClient()

        # Create image
        vision_image = vision.Image(content=content)

        # Detect text
        response = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: client.text_detection(image=vision_image, language_hints=[language] if language else None)
        )

        if response.error.message:
            raise RuntimeError(f"Google Vision error: {response.error.message}")

        texts = response.text_annotations
        if not texts:
            return OCRResult(text="", confidence=0, engine="google_vision")

        # First annotation is full text
        full_text = texts[0].description

        # Parse individual words/blocks
        blocks = []
        for text in texts[1:]:
            vertices = text.bounding_poly.vertices
            xs = [v.x for v in vertices]
            ys = [v.y for v in vertices]
            x, y = min(xs), min(ys)
            w, h = max(xs) - x, max(ys) - y

            blocks.append({
                "text": text.description,
                "confidence": 0.9,  # Google doesn't provide confidence
                "bbox": (x, y, w, h),
            })

        return OCRResult(
            text=full_text,
            confidence=0.9,
            blocks=blocks,
            engine="google_vision",
            language=language or "auto",
        )

    async def _extract_aws_textract(
        self,
        image: Image.Image,
        language: str = None,
        detail: int = 1,
    ) -> OCRResult:
        """Extract text using AWS Textract"""
        try:
            import boto3
        except ImportError:
            raise RuntimeError("AWS SDK not available. Install: pip install boto3")

        # Convert image to bytes
        img_byte_arr = io.BytesIO()
        image.save(img_byte_arr, format='PNG')
        content = img_byte_arr.getvalue()

        # Initialize client
        session = boto3.Session(
            aws_access_key_id=self.config.aws_access_key,
            aws_secret_access_key=self.config.aws_secret_key,
            region_name=self.config.aws_region,
        )
        client = session.client('textract')

        # Detect text
        response = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: client.detect_document_text(Document={'Bytes': content})
        )

        # Parse blocks
        text_parts = []
        blocks = []

        for block in response.get('Blocks', []):
            if block['BlockType'] in ('LINE', 'WORD'):
                text_parts.append(block['Text'])
                bbox = block['Geometry']['BoundingBox']
                # Convert normalized coordinates to pixels
                width, height = image.size
                x = int(bbox['Left'] * width)
                y = int(bbox['Top'] * height)
                w = int(bbox['Width'] * width)
                h = int(bbox['Height'] * height)

                blocks.append({
                    "text": block['Text'],
                    "confidence": block['Confidence'] / 100.0,
                    "bbox": (x, y, w, h),
                    "block_type": block['BlockType'],
                })

        full_text = " ".join(text_parts)
        avg_confidence = sum(b['confidence'] for b in blocks) / len(blocks) if blocks else 0

        return OCRResult(
            text=full_text,
            confidence=avg_confidence,
            blocks=blocks,
            engine="aws_textract",
            language=language or "auto",
        )

    async def _extract_azure_vision(
        self,
        image: Image.Image,
        language: str = None,
        detail: int = 1,
    ) -> OCRResult:
        """Extract text using Azure Computer Vision"""
        try:
            from azure.cognitiveservices.vision.computervision import ComputerVisionClient
            from msrest.authentication import CognitiveServicesCredentials
        except ImportError:
            raise RuntimeError("Azure SDK not available. Install: pip install azure-cognitiveservices-vision-computervision")

        # Convert image to bytes
        img_byte_arr = io.BytesIO()
        image.save(img_byte_arr, format='PNG')
        content = img_byte_arr.getvalue()

        # Initialize client
        credentials = CognitiveServicesCredentials(self.config.azure_key)
        client = ComputerVisionClient(self.config.azure_endpoint, credentials)

        # Read text
        response = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: client.read_in_stream(io.BytesIO(content), language=language, raw=True)
        )

        # Get results
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: client.get_read_result(response.headers["Operation-Location"].split("/")[-1])
        )

        # Parse
        text_parts = []
        blocks = []

        if result.analyze_result:
            for page in result.analyze_result.read_results:
                for line in page.lines:
                    text_parts.append(line.text)
                    bbox = line.bounding_box  # [x1,y1,x2,y2,x3,y3,x4,y4]
                    xs = bbox[::2]
                    ys = bbox[1::2]
                    x, y = min(xs), min(ys)
                    w, h = max(xs) - x, max(ys) - y

                    blocks.append({
                        "text": line.text,
                        "confidence": 0.9,
                        "bbox": (int(x), int(y), int(w), int(h)),
                    })

        full_text = "\n".join(text_parts)
        return OCRResult(
            text=full_text,
            confidence=0.9,
            blocks=blocks,
            engine="azure_vision",
            language=language or "auto",
        )

    async def extract_from_screen_region(
        self,
        x: int, y: int, width: int, height: int,
        **kwargs,
    ) -> OCRResult:
        """Extract text from screen region (requires screenshot capability)"""
        # This would integrate with screenshot capture
        # For now, placeholder
        return OCRResult(
            text="",
            confidence=0,
            error="Screen region OCR not implemented",
        )

    async def find_text_location(
        self,
        image: Union[str, Path, bytes, Image.Image],
        search_text: str,
        case_sensitive: bool = False,
    ) -> list[tuple[int, int, int, int]]:
        """Find all locations of text in image"""
        result = await self.extract_text(image, detail=1)

        locations = []
        search = search_text if case_sensitive else search_text.lower()

        for block in result.blocks:
            block_text = block.get('text', '')
            compare_text = block_text if case_sensitive else block_text.lower()

            if search in compare_text:
                bbox = block.get('bbox', (0, 0, 0, 0))
                locations.append(bbox)

        return locations

    def get_available_engines(self) -> list[OCREngineType]:
        """Get list of available OCR engines"""
        engines = []

        if TESSERACT_AVAILABLE:
            engines.append(OCREngineType.TESSERACT)

        if PADDLEOCR_AVAILABLE:
            engines.append(OCREngineType.PADDLEOCR)

        # Cloud engines are available if configured
        if self.config.google_credentials_path:
            engines.append(OCREngineType.GOOGLE_VISION)

        if self.config.aws_access_key and self.config.aws_secret_key:
            engines.append(OCREngineType.AWS_TEXTRACT)

        if self.config.azure_endpoint and self.config.azure_key:
            engines.append(OCREngineType.AZURE_VISION)

        return engines


# Convenience functions
async def ocr_image(
    image: Union[str, Path, bytes, Image.Image],
    engine: OCREngineType = OCREngineType.TESSERACT,
    language: str = "eng",
    **kwargs,
) -> OCRResult:
    """Convenience function for OCR"""
    config = OCRConfig(engine=engine, language=language)
    ocr = OCREngine(config)
    return await ocr.extract_text(image, **kwargs)


async def ocr_find_text(
    image: Union[str, Path, bytes, Image.Image],
    search_text: str,
    engine: OCREngineType = OCREngineType.TESSERACT,
    **kwargs,
) -> list[tuple[int, int, int, int]]:
    """Find text locations in image"""
    config = OCRConfig(engine=engine)
    ocr = OCREngine(config)
    return await ocr.find_text_location(image, search_text, **kwargs)