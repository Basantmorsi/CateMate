import cloudinary
import cloudinary.exceptions
import cloudinary.uploader
import os

cloudinary.config(
    cloud_name= os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key= os.getenv("CLOUDINARY_API_KEY"),
    api_secret= os.getenv("CLOUDINARY_API_SECRET"),
)

def upload_image(file, folder:str = "catemate") -> dict:
    result = cloudinary.uploader.upload(file, folder=folder)
    return {
        "secure_url": result["secure_url"],
        "public_id": result["public_id"],
    }

def delete_image(public_id: str):
    # Cloudinary answers {"result": "ok"} when it deleted the file and
    # {"result": "not found"} when it was already gone; both mean the file no
    # longer exists. Anything else means it may still be there.
    answer = cloudinary.uploader.destroy(public_id)
    result = answer.get("result") if isinstance(answer, dict) else None
    if result not in ("ok", "not found"):
        raise cloudinary.exceptions.Error(f"Cloudinary did not delete {public_id}: {answer!r}")