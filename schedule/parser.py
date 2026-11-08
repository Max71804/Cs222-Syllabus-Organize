import os
import logging
from pathlib import Path
from docling.document_converter import DocumentConverter

# Set up clean logging output
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

class FolderParser:
    def __init__(self, input_dir="input_files", output_dir="output_text"):
        SCRIPT_DIR = Path(__file__).parent
        self.input_path = SCRIPT_DIR / input_dir
        self.output_path = SCRIPT_DIR / output_dir
        
        # Ensure your folders exist
        self.input_path.mkdir(exist_ok=True)
        self.output_path.mkdir(exist_ok=True)
        
        # Initialize Docling (downloads model weights on its very first run)
        logger.info("Initializing text extraction models...")
        self.converter = DocumentConverter()

    def process_all_files(self):
        # Support both PDF and DOCX files (case-insensitive)
        valid_extensions = {".pdf", ".docx"}
        files_to_process = [f for f in self.input_path.iterdir() if f.suffix.lower() in valid_extensions]

        if not files_to_process:
            logger.warning(f"No files found in '{self.input_path}/'. Drop some PDF or DOCX files there!")
            return

        logger.info(f"Found {len(files_to_process)} document(s) to parse.")

        for file_path in files_to_process:
            logger.info(f"Extracting structured text from: {file_path.name}")
            try:
                # Convert the file using Docling's layout-aware engine
                result = self.converter.convert(file_path)
                markdown_content = result.document.export_to_markdown()

                # Save the result with a .md extension in the output folder
                output_file = self.output_path / f"{file_path.stem}.md"
                output_file.write_text(markdown_content, encoding="utf-8")
                
                logger.info(f"Successfully saved clean Markdown to: {output_file.name}")
                
            except Exception as e:
                logger.error(f"Failed to process {file_path.name}: {e}")

if __name__ == "__main__":
    # Create the parser and execute the pipeline
    runner = FolderParser()
    runner.process_all_files()
