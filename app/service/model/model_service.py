from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.config.config import settings
from app.log.logger import get_model_logger
from app.service.client.api_client import GeminiApiClient

logger = get_model_logger()


class ModelService:
    async def get_gemini_models(self, api_key: str) -> Optional[Dict[str, Any]]:
        api_client = GeminiApiClient(base_url=settings.BASE_URL)
        gemini_models = await api_client.get_models(api_key)

        if gemini_models is None:
            logger.error("Failed to get the model list from the API client.")
            return None

        try:
            filtered_models_list = []
            for model in gemini_models.get("models", []):
                model_id = model["name"].split("/")[-1]
                if model_id not in settings.FILTERED_MODELS:
                    filtered_models_list.append(model)
                else:
                    logger.debug(f"Filtered out model: {model_id}")

            gemini_models["models"] = filtered_models_list
            return gemini_models
        except Exception as e:
            logger.error(f"Error processing the model list: {e}")
            return None

    @staticmethod
    def ensure_base_model_id(
        model: Dict[str, Any], force_base_model_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Ensure the Gemini model dict contains a baseModelId field placed right after the name field.
        - If force_base_model_id is given (e.g. derived models), force that value;
        - otherwise, if the model already has a non-empty baseModelId, keep it;
        - otherwise extract it from the name field (stripping the 'models/' prefix).
        """
        if not isinstance(model, dict):
            return model

        name = model.get("name", "")
        existing_base_id = model.get("baseModelId")

        if force_base_model_id is not None:
            target_base_id = force_base_model_id
        elif existing_base_id:
            target_base_id = existing_base_id
        else:
            target_base_id = name.split("/", maxsplit=1)[-1] if name else ""

        ordered_model: Dict[str, Any] = {}
        if "name" in model:
            for key, value in model.items():
                if key == "baseModelId":
                    continue
                ordered_model[key] = value
                if key == "name":
                    ordered_model["baseModelId"] = target_base_id
        else:
            ordered_model["baseModelId"] = target_base_id
            for key, value in model.items():
                if key != "baseModelId":
                    ordered_model[key] = value

        return ordered_model

    def build_gemini_models_response(
        self, models_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Build the Gemini model list response with baseModelId and derived models (search, image, non-thinking)."""
        models_json = deepcopy(models_data)
        base_models = [
            self.ensure_base_model_id(m) for m in models_json.get("models", [])
        ]
        models_json["models"] = base_models

        model_mapping = {
            x.get("name", "").split("/", maxsplit=1)[-1]: x
            for x in base_models
            if isinstance(x, dict)
        }

        def add_derived_model(base_name: str, suffix: str, display_suffix: str):
            model = model_mapping.get(base_name)
            if not model:
                logger.warning(
                    f"Base model '{base_name}' not found for derived model '{suffix}'."
                )
                return
            item = deepcopy(model)
            derived_id = f"{base_name}{suffix}"
            item["name"] = f"models/{derived_id}"
            display_name = f'{item.get("displayName", base_name)}{display_suffix}'
            item["displayName"] = display_name
            item["description"] = display_name
            item = self.ensure_base_model_id(item, force_base_model_id=derived_id)
            models_json["models"].append(item)

        if settings.SEARCH_MODELS:
            for name in settings.SEARCH_MODELS:
                add_derived_model(name, "-search", " For Search")
        if settings.IMAGE_MODELS:
            for name in settings.IMAGE_MODELS:
                add_derived_model(name, "-image", " For Image")
        if settings.THINKING_MODELS:
            for name in settings.THINKING_MODELS:
                add_derived_model(name, "-non-thinking", " Non Thinking")

        return models_json

    async def get_gemini_openai_models(self, api_key: str) -> Optional[Dict[str, Any]]:
        """Get Gemini models and convert them to OpenAI format"""
        gemini_models = await self.get_gemini_models(api_key)
        if gemini_models is None:
            return None
        
        return await self.convert_to_openai_models_format(gemini_models)

    async def convert_to_openai_models_format(
        self, gemini_models: Dict[str, Any]
    ) -> Dict[str, Any]:
        openai_format = {"object": "list", "data": [], "success": True}

        for model in gemini_models.get("models", []):
            model_id = model["name"].split("/")[-1]
            openai_model = {
                "id": model_id,
                "object": "model",
                "created": int(datetime.now(timezone.utc).timestamp()),
                "owned_by": "google",
                "permission": [],
                "root": model["name"],
                "parent": None,
            }
            openai_format["data"].append(openai_model)

            if model_id in settings.SEARCH_MODELS:
                search_model = openai_model.copy()
                search_model["id"] = f"{model_id}-search"
                openai_format["data"].append(search_model)
            if model_id in settings.IMAGE_MODELS:
                image_model = openai_model.copy()
                image_model["id"] = f"{model_id}-image"
                openai_format["data"].append(image_model)
            if model_id in settings.THINKING_MODELS:
                non_thinking_model = openai_model.copy()
                non_thinking_model["id"] = f"{model_id}-non-thinking"
                openai_format["data"].append(non_thinking_model)

        if settings.CREATE_IMAGE_MODEL:
            image_model = openai_model.copy()
            image_model["id"] = f"{settings.CREATE_IMAGE_MODEL}-chat"
            openai_format["data"].append(image_model)
        return openai_format

    async def check_model_support(self, model: str) -> bool:
        if not model or not isinstance(model, str):
            return False

        model = model.strip()
        if model.endswith("-search"):
            model = model[:-7]
            return model in settings.SEARCH_MODELS
        if model.endswith("-image"):
            model = model[:-6]
            return model in settings.IMAGE_MODELS

        return model not in settings.FILTERED_MODELS
