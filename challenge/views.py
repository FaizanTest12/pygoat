from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.generic import View
from django.views.decorators.csrf import csrf_exempt
import subprocess
import re
from .utility import get_free_port
from .models import Challenge, UserChallenge
# Create your views here.

# Whitelist of allowed Docker images (in production, this should be configurable)
ALLOWED_DOCKER_IMAGES = [
    'nginx:latest',
    'apache:latest', 
    'python:3.9',
    'node:16',
    'mysql:8.0',
    'postgres:13',
    'redis:6.2',
    'ubuntu:20.04',
    'alpine:latest'
]

def validate_docker_image(image_name):
    """Validate docker image name against whitelist"""
    if not image_name or not isinstance(image_name, str):
        return False
    # Remove any potential command injection attempts
    if any(char in image_name for char in [';', '&', '|', '$', '`', '(', ')', '<', '>', '\n', '\r']):
        return False
    return image_name in ALLOWED_DOCKER_IMAGES

def validate_port(port):
    """Validate port number"""
    if not isinstance(port, int):
        return False
    return 1 <= port <= 65535

def validate_container_id(container_id):
    """Validate Docker container ID format"""
    if not container_id or not isinstance(container_id, str):
        return False
    # Docker container IDs are typically 64-character hexadecimal strings
    # but can be shortened to 12 characters, allow both formats
    pattern = r'^[a-f0-9]{12,64}$'
    return bool(re.match(pattern, container_id))


class DoItFast(View):
    def get(self, request, challenge):
        if not request.user.is_authenticated:
            return redirect('login')
        
        try:
            chal = Challenge.objects.get(name=challenge)
        except Exception as e:
            return render(request, 'chal-not-found.html')

        try:
            user_chal = UserChallenge.objects.get(user=request.user, challenge=chal)
            return render(request, 'challenge.html', {'chal': chal, 'user_chal': user_chal})
        except:
            return render(request, 'challenge.html', {'chal': chal, 'user_chal': None})
    
    def post(self, request, challenge):
        user_chall_exists = False
        if not request.user.is_authenticated:
            return redirect('login')
        
        try: # checking the existance of challenge
            chal = Challenge.objects.get(name=challenge)
        except Exception as e:
            return render(request, 'chal-not-found.html')

        try: # checking if he attempted it before or not, if yes then check if the container is live or not
            user_chal = UserChallenge.objects.get(user=request.user, challenge=chal)
            if user_chal.is_live:
                return JsonResponse({'message':'already running', 'status': '200', 'endpoint': f'http://localhost:{user_chal.port}'})
            user_chall_exists = True
        except:
            pass

        port = get_free_port(8000, 8100)
        if port == None:
            return JsonResponse({'message': 'failed', 'status': '500', 'endpoint': 'None'})
        
        # Validate docker image and port before using them
        if not validate_docker_image(chal.docker_image):
            return JsonResponse({'message': 'Invalid docker image', 'status': '400', 'endpoint': 'None'})
        
        if not validate_port(chal.docker_port):
            return JsonResponse({'message': 'Invalid docker port', 'status': '400', 'endpoint': 'None'})
        
        # Use subprocess with list arguments to prevent command injection
        docker_cmd = [
            'docker', 'run', '-d', 
            '-p', f'{port}:{chal.docker_port}', 
            chal.docker_image
        ]
        
        try:
            process = subprocess.Popen(docker_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            output, error = process.communicate()
            
            if process.returncode != 0:
                return JsonResponse({'message': 'Docker command failed', 'status': '500', 'endpoint': 'None'})
                
            container_id = output.decode('utf-8').strip()
            
            # Validate the returned container ID
            if not validate_container_id(container_id):
                return JsonResponse({'message': 'Invalid container ID returned', 'status': '500', 'endpoint': 'None'})
                
        except Exception as e:
            return JsonResponse({'message': 'Failed to start container', 'status': '500', 'endpoint': 'None'})
        
        if user_chall_exists:
            # TODO : reuse the container instead of creaing the new one
            user_chal.container_id = container_id
            user_chal.port = port
            user_chal.is_live = True
            user_chal.save()
        else:
            user_chal = UserChallenge(user=request.user, challenge=chal, container_id=container_id, port=port)
            user_chal.save()
        # save the output in database for stoping the container 
        return JsonResponse({'message': 'success', 'status': '200', 'endpoint': f'http://localhost:{port}'})



    def delete(self, request, challenge):
        if not request.user.is_authenticated:
            return redirect('login')
    
        try:
            chal = Challenge.objects.get(name=challenge)
            user_chal = UserChallenge.objects.get(user=request.user, challenge=chal)
        except Exception as e:
            return JsonResponse({'message': 'failed', 'status': '500'})

        # Validate container ID before using it
        if not validate_container_id(user_chal.container_id):
            return JsonResponse({'message': 'Invalid container ID', 'status': '400'})
        
        user_chal.is_live = False
        user_chal.save()
        
        # Use subprocess with list arguments to prevent command injection
        docker_cmd = ['docker', 'stop', user_chal.container_id]
        
        try:
            process = subprocess.Popen(docker_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            output, error = process.communicate()
            
            if process.returncode != 0:
                return JsonResponse({'message': 'Failed to stop container', 'status': '500'})
                
        except Exception as e:
            return JsonResponse({'message': 'Failed to stop container', 'status': '500'})
            
        return JsonResponse({'message': 'success', 'status': '200'})
    
    def put(self, request, challange):
        # TODO : implement flag checking
        return "not implemented"
    