from typing import List
from fastapi import APIRouter, FastAPI, HTTPException, Query, UploadFile, BackgroundTasks
from fastapi.responses import JSONResponse
from celery.result import AsyncResult
from app.pipeline.presentation_summarization import gen_summary
import shutil
import os
from app.core.logging_config import logger
from urllib.parse import quote, unquote

from app.repositories.document_sync import get_documents_by_authors_sync, get_document_list_sync, get_document_by_file_path_sync
from app.schema.results.document import Document

router = APIRouter()


@router.post("/upload")
async def upload_document(
    file: UploadFile, origin_ext_path: str, origin_dir_path: str, force_rerun: bool
):
  logger.info(f"Uploading file: {file.filename} {origin_ext_path}")
  upload_directory = os.getenv("UPLOAD_DIRECTORY")
  if not upload_directory:
    raise HTTPException(
        status_code=500, detail="Upload directory is not configured."
    )

  # If origin_dir_path is provided, append it to the upload_directory
  if origin_dir_path:
    # Decode the URL-safe origin_dir_path
    decoded_dir_path = unquote(origin_dir_path)
    upload_directory = os.path.join(upload_directory, decoded_dir_path)

  # Ensure the directory exists
  os.makedirs(upload_directory, exist_ok=True)

  file_location = os.path.join(upload_directory, file.filename)
  try:
    with open(file_location, "wb") as buffer:
      shutil.copyfileobj(file.file, buffer)
  except Exception as e:
    # Handle file save errors gracefully
    raise HTTPException(status_code=500, detail=f"Error saving file: {str(e)}")

  # Start the background task
  task = gen_summary.delay(
      file_location=file_location,
      origin_ext_path=origin_ext_path,
      force_run=force_rerun,
  )
  return {"task_id": task.id, "message": "Document processing started."}


@router.get("/status/{task_id}")
async def get_task_status(task_id: str):
  task_result = AsyncResult(task_id)
  if task_result.state == "PENDING":
    return {"status": "Processing", "task_id": task_id}
  elif task_result.state == "SUCCESS":
    return {"status": "Completed", "result": task_result.result}
  elif task_result.state == "FAILURE":
    return {"status": "Failed", "message": str(task_result.info)}
  return {"status": task_result.state}


@router.get("/results/{task_id}")
async def get_task_result(task_id: str):
  task_result = AsyncResult(task_id)
  if task_result.state == "SUCCESS":
    return {"status": "Completed", "result": task_result.result}
  return {"status": "Not available"}


@router.get("/documents/by-authors", response_model=List[Document])
def fetch_documents_by_authors(authors: List[str] = Query(..., description="List of author names to search for")):
  """
  Fetch documents containing any of the provided author names (partial and case-insensitive match).
  """
  if not authors:
    raise HTTPException(
        status_code=400, detail="At least one author name must be provided.")

  try:
    documents = get_documents_by_authors_sync(authors)
    return documents
  except Exception as e:
    logger.error(f"Error fetching documents by authors: {str(e)}")
    raise HTTPException(
        status_code=500, detail="Failed to retrieve documents.")


@router.get("/documents", response_model=List[str])
def fetch_all_document_file_paths():
  """
  Fetch all document file paths.
  """
  try:
    file_paths = get_document_list_sync()
    return file_paths
  except Exception as e:
    logger.error(f"Error fetching all document file paths: {str(e)}")
    raise HTTPException(
        status_code=500, detail="Failed to retrieve document file paths.")


@router.get("/documents/by-file-path", response_model=Document)
def fetch_documents_by_file_path(file_path: str):
  """
  Fetch documents by their file path.
  """
  try:
    document = get_document_by_file_path_sync(file_path)
    return document
  except Exception as e:
    logger.error(f"Error fetching documents by file path: {str(e)}")
    raise HTTPException(
        status_code=500, detail="Failed to retrieve documents by file path.")
