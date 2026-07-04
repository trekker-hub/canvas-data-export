import requests
import os
import re
import yaml
from pathlib import Path

def load_credentials(config_path="credentials.yaml"):
    with open(config_path, "r") as f:
        return yaml.full_load(f)

def get_courses(base_url, headers):
    """Get all courses for the user"""
    courses = []
    url = f"{base_url}/api/v1/courses"
    params = {"per_page": 100}
    
    while url:
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        courses.extend(response.json())
        
        url = response.links.get("next", {}).get("url")
        params = {}
    
    return courses

def get_modules(base_url, course_id, headers):
    """Get all modules for a course"""
    modules = []
    url = f"{base_url}/api/v1/courses/{course_id}/modules"
    params = {"per_page": 100}
    
    while url:
        response = requests.get(url, headers=headers, params=params)
        if response.status_code in [403, 404]:
            return []
        response.raise_for_status()
        modules.extend(response.json())
        
        url = response.links.get("next", {}).get("url")
        params = {}
    
    return modules

def get_module_items(base_url, course_id, module_id, headers):
    """Get all items in a module"""
    items = []
    url = f"{base_url}/api/v1/courses/{course_id}/modules/{module_id}/items"
    params = {"per_page": 100}
    
    while url:
        response = requests.get(url, headers=headers, params=params)
        if response.status_code in [403, 404]:
            return []
        response.raise_for_status()
        items.extend(response.json())
        
        url = response.links.get("next", {}).get("url")
        params = {}
    
    return items

def get_page_content(base_url, course_id, page_url, headers):
    """Get the HTML content of a specific page"""
    url = f"{base_url}/api/v1/courses/{course_id}/pages/{page_url}"
    response = requests.get(url, headers=headers)
    if response.status_code in [403, 404]:
        return None
    response.raise_for_status()
    return response.json()

def get_file_info(base_url, file_id, headers):
    """Get file metadata including download URL"""
    url = f"{base_url}/api/v1/files/{file_id}"
    response = requests.get(url, headers=headers)
    if response.status_code in [403, 404]:
        return None
    response.raise_for_status()
    return response.json()

def get_file_info_by_course(base_url, course_id, file_id, headers):
    """Get file metadata using course-specific endpoint"""
    url = f"{base_url}/api/v1/courses/{course_id}/files/{file_id}"
    response = requests.get(url, headers=headers)
    if response.status_code in [403, 404]:
        return None
    response.raise_for_status()
    return response.json()

def extract_file_ids(html_content, course_id):
    """Extract file IDs from HTML content"""
    if not html_content:
        return []
    
    patterns = [
        rf'/courses/{course_id}/files/(\d+)',
        r'/files/(\d+)',
    ]
    
    file_ids = set()
    for pattern in patterns:
        matches = re.findall(pattern, html_content)
        file_ids.update(matches)
    
    return list(file_ids)

def download_file(file_info, output_dir, headers):
    """Download a file given its metadata"""
    if not file_info:
        return False
    
    download_url = file_info.get("url")
    filename = file_info.get("display_name") or file_info.get("filename")
    
    if not download_url or not filename:
        return False
    
    filepath = output_dir / filename
    
    if filepath.exists():
        print(f"      Already exists: {filename}")
        return True
    
    try:
        response = requests.get(download_url, headers=headers, stream=True)
        response.raise_for_status()
        
        with open(filepath, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        print(f"      Downloaded: {filename}")
        return True
    except Exception as e:
        print(f"      Failed to download {filename}: {e}")
        return False

def sanitize_filename(name):
    """Remove invalid characters from filename"""
    return re.sub(r'[<>:"/\\|?*]', '_', name)

def main():
    # Load credentials
    creds = load_credentials()
    base_url = creds["API_URL"].rstrip("/")
    headers = {"Authorization": f"Bearer {creds['API_KEY']}"}
    
    # Create output directory
    output_base = Path("embedded_files")
    output_base.mkdir(exist_ok=True)
    
    print("Fetching courses...")
    courses = get_courses(base_url, headers)
    print(f"Found {len(courses)} courses\n")
    
    total_downloaded = 0
    
    for course in courses:
        course_id = course.get("id")
        course_name = course.get("name") or course.get("course_code") or f"Course_{course_id}"
        
        if not course.get("name"):
            continue
        
        print(f"Processing: {course_name}")
        
        # Create course directory
        course_dir = output_base / sanitize_filename(course_name)
        course_dir.mkdir(exist_ok=True)
        
        # Get all modules
        modules = get_modules(base_url, course_id, headers)
        
        if not modules:
            print("  No modules found or no access\n")
            continue
        
        print(f"  Found {len(modules)} modules")
        
        course_file_ids = set()
        
        for module in modules:
            module_id = module.get("id")
            module_name = module.get("name", "Unknown Module")
            
            items = get_module_items(base_url, course_id, module_id, headers)
            
            for item in items:
                item_type = item.get("type")
                
                # Direct file items
                if item_type == "File":
                    content_id = item.get("content_id")
                    if content_id:
                        course_file_ids.add(str(content_id))
                
                # Page items - get content and extract file links
                elif item_type == "Page":
                    page_url = item.get("page_url")
                    if page_url:
                        page_content = get_page_content(base_url, course_id, page_url, headers)
                        if page_content and page_content.get("body"):
                            file_ids = extract_file_ids(page_content["body"], course_id)
                            course_file_ids.update(file_ids)
        
        print(f"  Found {len(course_file_ids)} files to download")
        
        # Download each file
        for file_id in course_file_ids:
            # Try course-specific endpoint first
            file_info = get_file_info_by_course(base_url, course_id, file_id, headers)
            if not file_info:
                # Fall back to global endpoint
                file_info = get_file_info(base_url, file_id, headers)
            
            if file_info:
                if download_file(file_info, course_dir, headers):
                    total_downloaded += 1
        
        print()
    
    print(f"Done! Downloaded {total_downloaded} files total.")
    print(f"Files saved to: {output_base.absolute()}")

if __name__ == "__main__":
    main()