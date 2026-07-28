"""Turns a food photo into a list of items with estimated nutrition.
Only the text result goes into chat history, never the image itself."""
import base64
from typing import List

from langchain.chat_models import init_chat_model
from langchain.messages import HumanMessage
from pydantic import BaseModel, Field

from app.core.config import settings

VISION_PROMPT = """You are a nutrition estimator looking at a photo a user took \
of their food or drink. Identify each distinct item and estimate realistic \
nutrition for the portion shown. Round sensibly. If the photo has no \
identifiable food or drink, return an empty items list and say why in note."""


class FoodItem(BaseModel):
    name: str = Field(description="Short name, e.g. 'grilled chicken breast'")
    calories: int = Field(description="Estimated calories for the portion shown")
    protein_g: float = Field(description="Protein grams for the portion shown")
    fat_g: float = Field(description="Fat grams for the portion shown")
    carbs_g: float = Field(description="Carb grams for the portion shown")


class MealEstimate(BaseModel):
    items: List[FoodItem] = Field(description="One entry per distinct food/drink item")
    note: str = Field(description="One short sentence: what the photo shows, or why nothing could be identified")


_vision_model = None


def _get_vision_model():
    global _vision_model
    if _vision_model is None:
        _vision_model = init_chat_model(
            f"openai:{settings.OPENAI_MODEL}",
            temperature=0.2,
            api_key=settings.OPENAI_API_KEY,
        ).with_structured_output(MealEstimate)
    return _vision_model


async def estimate_meal(image_bytes: bytes, mime_type: str) -> MealEstimate:
    data_url = f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode()}"
    message = HumanMessage(content=[
        {"type": "text", "text": VISION_PROMPT},
        # low detail is plenty for spotting food and way cheaper
        {"type": "image_url", "image_url": {"url": data_url, "detail": "low"}},
    ])
    return await _get_vision_model().ainvoke([message])
