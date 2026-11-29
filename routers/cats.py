import logging
import cloudinary.exceptions
from fastapi import APIRouter, HTTPException, Query, status, UploadFile
from fastapi.params import File
from fastapi.responses import RedirectResponse
from sqlmodel import select, func, Session
from CateMate.models.breed import Breed
from CateMate.models.cat import Cat, CatGender
from CateMate.models.city import City
from CateMate.models.owner import Owner
from CateMate.models.catphoto import CatPhoto
from CateMate.models.like import Like
from CateMate.models.message import Message
from CateMate.schemas.cat import CatBrowseRead, CatCreate, CatRead, CatUpdate
from CateMate.schemas.catphoto import CatPhotoRead
from CateMate.utils.auth import CurrentOwnerId, OptionalOwner
from CateMate.utils.distance import distance_km
from CateMate.db import SessionDep
from CateMate.utils.cloudinary import delete_image, upload_image

router = APIRouter(prefix="/cats", tags=["Cats"])
logger = logging.getLogger(__name__)

# The Cloudinary free plan's limit for one image.
MAX_PHOTO_BYTES = 10 * 1024 * 1024

# Browse order: newest cat first. Cat.id breaks ties, because migrated and
# seeded cats share one created_at.
NEWEST_FIRST = (Cat.created_at.desc(), Cat.id.desc())

def select_cat(cat_id: int, session:Session):
    cat = session.get(Cat, cat_id)
    if not cat:
        raise HTTPException(status_code=404, detail="Cat not found")
    return cat

def check_cat_and_owner(cat_id: int, owner_id: int, session: Session):
    cat = select_cat(cat_id, session)
    if cat.owner_id != owner_id:
        raise HTTPException(status_code=403, detail="Not your cat")
    return cat


@router.get("/", response_model=list[CatRead] , status_code=status.HTTP_200_OK)
def get_cats(session: SessionDep, owner_id: CurrentOwnerId):
    cats = session.exec(select(Cat).where(Cat.owner_id==owner_id)).all()
    return cats

@router.get("/city/{city_id}", response_model=list[CatRead] , status_code=status.HTTP_200_OK)
def get_cat_by_city(session: SessionDep, city_id: int):
    cats = session.exec(select(Cat).join(Owner, Cat.owner_id == Owner.id).where(Owner.city_id==city_id).order_by(*NEWEST_FIRST)).all()
    return cats

@router.get("/breed/{breed_id}", response_model=list[CatRead] , status_code=status.HTTP_200_OK)
def get_cat_by_breed(session: SessionDep, breed_id: int):
    cats = session.exec(select(Cat).where(Cat.breed_id==breed_id).order_by(*NEWEST_FIRST)).all()
    return cats

# Public: every cat on the platform. Registered before /{cat_id} so "all" is
# not matched as a cat id.
@router.get("/all", response_model=list[CatRead], status_code=status.HTTP_200_OK)
def get_all_cats(session: SessionDep):
    cats = session.exec(select(Cat).order_by(*NEWEST_FIRST)).all()
    return cats

# Public Browse search. Registered before /{cat_id}. Every filter is optional and
# they all combine. A logged-in visitor also gets an approximate distance and can
# limit the results to a radius (nearest first).
@router.get("/search", response_model=list[CatBrowseRead], status_code=status.HTTP_200_OK)
def search_cats(
    session: SessionDep,
    viewer: OptionalOwner,
    city_id: int | None = None,
    breed_id: int | None = None,
    gender: CatGender | None = None,
    color: str | None = None,
    min_age: int | None = Query(default=None, ge=0),
    max_age: int | None = Query(default=None, ge=0),
    hide_mine: bool = False,
    max_distance_km: int | None = Query(default=None, ge=1, le=20000),
):
    if min_age is not None and max_age is not None and min_age > max_age:
        raise HTTPException(status_code=422, detail="min_age cannot be greater than max_age")
    if max_distance_km is not None:
        if viewer is None:
            raise HTTPException(status_code=401, detail="Log in to search by distance")
        if viewer.latitude is None or viewer.longitude is None:
            raise HTTPException(status_code=400, detail="Set your location in your profile first")

    query = (
        select(Cat, Owner, City, Breed)
        .join(Owner, Cat.owner_id == Owner.id)
        .join(City, Owner.city_id == City.id)
        .join(Breed, Cat.breed_id == Breed.id)
        .order_by(*NEWEST_FIRST)
    )
    if city_id is not None:
        query = query.where(Owner.city_id == city_id)
    if breed_id is not None:
        query = query.where(Cat.breed_id == breed_id)
    if gender is not None:
        query = query.where(Cat.gender == gender)
    if color:
        query = query.where(func.lower(Cat.color) == color.lower())
    if min_age is not None:
        query = query.where(Cat.age >= min_age)
    if max_age is not None:
        query = query.where(Cat.age <= max_age)
    if hide_mine and viewer:
        query = query.where(Cat.owner_id != viewer.id)

    can_measure = viewer is not None and viewer.latitude is not None and viewer.longitude is not None
    results = []
    for cat, owner, city, breed in session.exec(query).all():
        distance = None
        if can_measure and owner.latitude is not None and owner.longitude is not None:
            distance = distance_km(viewer.latitude, viewer.longitude, owner.latitude, owner.longitude)
        results.append(CatBrowseRead(
            **cat.model_dump(),
            owner_name=owner.name,
            city_name=city.name,
            breed_name=breed.name,
            distance_km=distance,
        ))

    if max_distance_km is not None:
        # Cats whose owner has no location can't be placed, so they drop out.
        # The query is already newest first and sort() is stable, so cats at the
        # same distance stay newest first.
        results = [r for r in results if r.distance_km is not None and r.distance_km <= max_distance_km]
        results.sort(key=lambda r: r.distance_km)
    return results

# Public: the colours in use, for the Browse colour filter.
@router.get("/colors", response_model=list[str], status_code=status.HTTP_200_OK)
def get_colors(session: SessionDep):
    return session.exec(select(func.lower(Cat.color)).distinct().order_by(func.lower(Cat.color))).all()

@router.get("/{cat_id}", response_model=CatRead, status_code=status.HTTP_200_OK)
def get_cat(session: SessionDep, cat_id: int, owner_id: CurrentOwnerId):
    cat = check_cat_and_owner(cat_id, owner_id, session)
    cat = session.exec(select(Cat).where(Cat.id == cat_id).where(Cat.owner_id==owner_id)).first()
    return cat

@router.patch("/{cat_id}", response_model=CatRead, status_code=status.HTTP_200_OK)
def update_cat(cat_id:int, updated_cat:CatUpdate, session: SessionDep, owner_id: CurrentOwnerId):
    cat = check_cat_and_owner(cat_id, owner_id, session)
    cat_data = updated_cat.model_dump(exclude_unset=True)
    for key, value in cat_data.items():
        setattr(cat, key, value)

    try:
        session.add(cat)
        session.commit()
        session.refresh(cat)
    except Exception:
        session.rollback()
        raise HTTPException(status_code=500, detail="Failed to update cat")

    return cat


@router.post("/", response_model= CatRead ,status_code=status.HTTP_201_CREATED)
def create_cate(session: SessionDep, cat_data:CatCreate, owner_id: CurrentOwnerId):
    try:
        new_cat=Cat(
            owner_id = owner_id,
            name = cat_data.name,
            age = cat_data.age,
            breed_id = cat_data.breed_id,
            gender = cat_data.gender,
            color = cat_data.color,
            notes = cat_data.notes
        )
        session.add(new_cat)
        session.commit()
        session.refresh(new_cat)
        return new_cat
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Cat not created")


@router.post("/{cat_id}/images", status_code=status.HTTP_201_CREATED)
def upload_cat_image(cat_id:int, session: SessionDep, owner_id: CurrentOwnerId, image: UploadFile = File(...)):
    cat = check_cat_and_owner(cat_id, owner_id, session)
    # Checked here so obviously wrong files never reach Cloudinary.
    if not (image.content_type or "").startswith("image/"):
        raise HTTPException(status_code=400, detail="Only image files can be uploaded.")
    if image.size is not None and image.size > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="Photo is too large (max 10 MB).")

    # The real Cloudinary error is logged for us; the user only gets a short message.
    try:
        result = upload_image(image.file, folder=f"catemate/cats/{cat_id}")
    except cloudinary.exceptions.BadRequest:
        logger.exception("Cloudinary rejected the photo for cat %s", cat_id)
        raise HTTPException(status_code=400, detail="This file isn't a supported image.")
    except cloudinary.exceptions.Error:
        logger.exception("Cloudinary upload failed for cat %s", cat_id)
        raise HTTPException(status_code=502, detail="Couldn't save the photo right now. Please try again later.")

    cat_photo = CatPhoto(
        cat_id=cat_id,
        file_path=result["secure_url"],
        public_id=result["public_id"],
    )

    try:
        session.add(cat_photo)
        session.commit()
        session.refresh(cat_photo)
    except Exception:
        session.rollback()
        logger.exception("Saving the photo row failed for cat %s; removing the uploaded file", cat_id)
        try:
            delete_image(result["public_id"])
        except cloudinary.exceptions.Error:
            logger.exception("Could not remove orphaned Cloudinary file %s", result["public_id"])
        raise HTTPException(status_code=500, detail="Failed to save image")

    return cat_photo

@router.get("/{cat_id}/images", response_model= list[CatPhotoRead] ,status_code=status.HTTP_200_OK)
def get_cat_images(cat_id:int, session: SessionDep):

    select_cat(cat_id, session)
    images = session.exec(select(CatPhoto).where(CatPhoto.cat_id == cat_id)).all()
    return images

@router.get("/{cat_id}/images/{image_id}")
def get_image(cat_id:int, image_id:int, session:SessionDep, owner_id: CurrentOwnerId):
    cat = check_cat_and_owner(cat_id, owner_id, session)
    image = session.exec(select(CatPhoto).where(CatPhoto.cat_id == cat_id ).where(CatPhoto.id == image_id)).first()
    if not image:
        raise HTTPException(status_code=404, detail="Photo not found")
    return RedirectResponse(image.file_path)

@router.delete("/{cat_id}/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_cat_image(cat_id:int, image_id:int, session:SessionDep, owner_id: CurrentOwnerId):
    cat = check_cat_and_owner(cat_id, owner_id, session)
    image = session.exec(select(CatPhoto).where(CatPhoto.cat_id == cat_id).where(CatPhoto.id == image_id)).first()
    if not image:
        raise HTTPException(status_code=404, detail="Photo not found")
    # Cloudinary first: if it fails the photo stays on the cat so the owner can retry,
    # and no file is left behind in Cloudinary without a row pointing to it.
    try:
        delete_image(image.public_id)
    except cloudinary.exceptions.Error:
        logger.exception("Cloudinary delete failed for photo %s of cat %s", image_id, cat_id)
        raise HTTPException(status_code=502, detail="Couldn't delete the photo right now. Please try again later.")
    try:
        session.delete(image)
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status_code=500, detail="Failed to delete image")


@router.delete("/{cat_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_cat(cat_id: int, session: SessionDep, owner_id: CurrentOwnerId):
    cat = check_cat_and_owner(cat_id, owner_id, session)
    remove_cat_completely(session, cat)


def remove_cat_completely(session: Session, cat: Cat) -> None:
    """Delete a cat with every photo (Cloudinary and database) and its likes;
    messages about it are kept but unlinked. Raises 502 if Cloudinary fails."""
    cat_id = cat.id

    # 1. Photos, one at a time: Cloudinary first, then the row. If Cloudinary
    #    fails the cat is kept; photos already removed stay removed, so trying
    #    again carries on where it stopped and no row points at a missing file.
    photos = session.exec(select(CatPhoto).where(CatPhoto.cat_id == cat_id)).all()
    for photo in photos:
        try:
            delete_image(photo.public_id)
        except cloudinary.exceptions.Error:
            logger.exception("Cloudinary delete failed for photo %s while deleting cat %s", photo.id, cat_id)
            raise HTTPException(status_code=502, detail="Couldn't delete the cat's photos right now. Please try again later.")
        session.delete(photo)
        session.commit()

    # 2. Likes go, messages stay without the cat, then the cat: all or nothing.
    #    Nothing may keep the old id, because SQLite can give it to the next new cat.
    try:
        for like in session.exec(select(Like).where(Like.cat_id == cat_id)).all():
            session.delete(like)
        for message in session.exec(select(Message).where(Message.cat_id == cat_id)).all():
            message.cat_id = None
            session.add(message)
        session.delete(cat)
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("Deleting cat %s failed", cat_id)
        raise HTTPException(status_code=500, detail="Failed to delete cat")



#@router.get("/", response_model= list[CatRead] ,status_code=status.HTTP_200_OK)
#def get_cats(session:SessionDep):
 #   cats = session.exec(select(Cat)).all()
  #  print(type(cats[0]), cats[0])
   # return cats




#cloudinary.uploader.destroy(cat_image.public_id)