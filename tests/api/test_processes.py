# =================================================================
#
# Authors: Tom Kralidis <tomkralidis@gmail.com>
#          John A Stevenson <jostev@bgs.ac.uk>
#          Colin Blackburn <colb@bgs.ac.uk>
#          Bernhard Mallinger <bernhard.mallinger@eox.at>
#
# Copyright (c) 2026 Tom Kralidis
# Copyright (c) 2022 John A Stevenson and Colin Blackburn
#
# Permission is hereby granted, free of charge, to any person
# obtaining a copy of this software and associated documentation
# files (the "Software"), to deal in the Software without
# restriction, including without limitation the rights to use,
# copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the
# Software is furnished to do so, subject to the following
# conditions:
#
# The above copyright notice and this permission notice shall be
# included in all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
# EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
# OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
# NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
# HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
# WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
# FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
# OTHER DEALINGS IN THE SOFTWARE.
#
# =================================================================


import json
from http import HTTPStatus
import time
from unittest import mock

import pytest

from pygeoapi.api import API
from pygeoapi.api.processes import (
    describe_processes, execute_process, delete_job, get_job_result, get_jobs
)
from pygeoapi.formats import FORMAT_TYPES, F_HTML, F_JSON
from pygeoapi.plugin import InvalidPluginError
from pygeoapi.util import yaml_load

from tests.util import get_test_file_path, mock_api_request


@pytest.fixture()
def config_process_metadata() -> dict:
    """Returns a pygeoapi configuration with process metadata."""
    with open(get_test_file_path('pygeoapi-test-config-process-metadata.yml')) as fh:  # noqa
        return yaml_load(fh)


@pytest.fixture()
def config_process_metadata_invalid() -> dict:
    """Returns a pygeoapi configuration with invalid process metadata."""
    with open(get_test_file_path('pygeoapi-test-config-process-metadata-invalid.yml')) as fh:  # noqa
        return yaml_load(fh)


@pytest.fixture()
def api_process_metadata(config_process_metadata, openapi):
    return API(config_process_metadata, openapi)


@pytest.fixture()
def api_process_metadata_invalid(config_process_metadata_invalid, openapi):
    return API(config_process_metadata_invalid, openapi)


def test_describe_processes(config, api_):
    req = mock_api_request({'limit': '1'})
    # Test for description of single processes
    rsp_headers, code, response = describe_processes(api_, req)
    data = json.loads(response)
    assert code == HTTPStatus.OK
    assert len(data['processes']) == 1
    assert len(data['links']) == 3

    req = mock_api_request()

    # Test for undefined process
    rsp_headers, code, response = describe_processes(api_, req, 'foo')
    data = json.loads(response)
    assert code == HTTPStatus.NOT_FOUND
    assert data['code'] == 'NoSuchProcess'

    # Test for description of all processes
    rsp_headers, code, response = describe_processes(api_, req)
    data = json.loads(response)
    assert code == HTTPStatus.OK
    assert len(data['processes']) == 3
    assert len(data['links']) == 3

    # Test for particular, defined process
    rsp_headers, code, response = describe_processes(api_, req, 'hello-world')
    process = json.loads(response)
    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == FORMAT_TYPES[F_JSON]
    assert process['id'] == 'hello-world'
    assert process['version'] == '0.2.0'
    assert process['title'] == 'Hello World'
    assert len(process['keywords']) == 3
    assert len(process['links']) == 6
    assert len(process['inputs']) == 4
    assert len(process['outputs']) == 1
    assert len(process['outputTransmission']) == 1
    assert len(process['jobControlOptions']) == 2
    assert 'sync-execute' in process['jobControlOptions']
    assert 'async-execute' in process['jobControlOptions']

    # Check HTML response when requested in headers
    req = mock_api_request(HTTP_ACCEPT='text/html')
    rsp_headers, code, response = describe_processes(api_, req, 'hello-world')
    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == FORMAT_TYPES[F_HTML]
    # No language requested: return default from YAML
    assert rsp_headers['Content-Language'] == 'en-US'

    # Check JSON response when requested in headers
    req = mock_api_request(HTTP_ACCEPT='application/json')
    rsp_headers, code, response = describe_processes(api_, req, 'hello-world')
    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == FORMAT_TYPES[F_JSON]
    assert rsp_headers['Content-Language'] == 'en-US'

    # Check HTML response when requested with query parameter
    req = mock_api_request({'f': 'html'})
    rsp_headers, code, response = describe_processes(api_, req, 'hello-world')
    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == FORMAT_TYPES[F_HTML]
    # No language requested: return default from YAML
    assert rsp_headers['Content-Language'] == 'en-US'

    # Check JSON response when requested with query parameter
    req = mock_api_request({'f': 'json'})
    rsp_headers, code, response = describe_processes(api_, req, 'hello-world')
    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == FORMAT_TYPES[F_JSON]
    assert rsp_headers['Content-Language'] == 'en-US'

    # Check JSON response when requested with French language parameter
    req = mock_api_request({'lang': 'fr'})
    rsp_headers, code, response = describe_processes(api_, req, 'hello-world')
    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == FORMAT_TYPES[F_JSON]
    assert rsp_headers['Content-Language'] == 'fr-CA'
    process = json.loads(response)
    assert process['title'] == 'Bonjour le Monde'

    # Check JSON response when language requested in headers
    req = mock_api_request(HTTP_ACCEPT_LANGUAGE='fr')
    rsp_headers, code, response = describe_processes(api_, req, 'hello-world')
    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == FORMAT_TYPES[F_JSON]
    assert rsp_headers['Content-Language'] == 'fr-CA'

    # Test for undefined process
    req = mock_api_request()
    rsp_headers, code, response = describe_processes(api_, req,
                                                     'goodbye-world')
    data = json.loads(response)
    assert code == HTTPStatus.NOT_FOUND
    assert data['code'] == 'NoSuchProcess'
    assert rsp_headers['Content-Type'] == FORMAT_TYPES[F_JSON]

    # Test describe doesn't crash if example is missing
    req = mock_api_request()
    processor = api_.manager.get_processor('hello-world')
    example = processor.metadata.pop('example')
    rsp_headers, code, response = describe_processes(api_, req)
    processor.metadata['example'] = example
    data = json.loads(response)
    assert code == HTTPStatus.OK
    assert len(data['processes']) == 3


def test_describe_processes_metadata(config_process_metadata,
                                     api_process_metadata):

    req = mock_api_request({'limit': 1})
    # Test for description of single processes
    rsp_headers, code, response = describe_processes(
        api_process_metadata, req, 'echo')
    data = json.loads(response)
    assert code == HTTPStatus.OK
    assert len(data['jobControlOptions']) == 2
    assert 'sync-execute' in data['jobControlOptions']
    assert 'async-execute' in data['jobControlOptions']
    assert len(data['outputTransmission']) == 2
    assert 'value' in data['outputTransmission']
    assert 'reference' in data['outputTransmission']


def test_describe_processes_metadata_invalid(
        config_process_metadata_invalid, api_process_metadata_invalid):

    req = mock_api_request({'limit': 1})

    with pytest.raises(InvalidPluginError):
        rsp_headers, code, response = describe_processes(
            api_process_metadata_invalid, req, 'echo')


def test_execute_process(config, api_):
    req_body_0 = {
        'inputs': {
            'name': 'Test'
        }
    }
    req_body_1 = {
        'inputs': {
            'name': 'Test'
        },
        'response': 'document'
    }
    req_body_2 = {
        'inputs': {
            'name': 'Tést'
        }
    }
    req_body_3 = {
        'inputs': {
            'name': 'Tést',
            'message': 'This is a test.'
        }
    }
    req_body_4 = {
        'inputs': {
            'foo': 'Tést'
        }
    }
    req_body_5 = {
        'inputs': {}
    }
    req_body_6 = {
        'inputs': {
            'name': None
        }
    }
    req_body_7 = {
        'inputs': {
            'name': 'Test'
        },
        'subscriber': {
            'successUri': 'https://example.com/success',
            'inProgressUri': 'https://example.com/inProgress',
            'failedUri': 'https://example.com/failed'
        }
    }
    req_body_8 = {
        'inputs': {
            'name': 'Test'
        },
        'subscriber': {
            'successUri': 'http://127.0.0.1/success',
            'inProgressUri': 'http://127.0.0.1/inProgress',
            'failedUri': 'http://127.0.0.1/failed'
        }
    }
    req_body_9 = {
        'inputs': {
            'name': 'Test document'
        },
        'response': 'document'
    }
    req_body_10 = {
        'inputs': {
            'name': 'Test document'
        }
    }
    req_body_11 = {
        'inputs': {
            'name': 'Test document as bytes response',
            'as_bytes': True
        }
    }
    req_body_12 = {
        'inputs': {
            'name': 'Test document as text/plain media type',
            'media_type': 'text/plain'
        }
    }

    cleanup_jobs = set()

    # Test posting empty payload to existing process
    req = mock_api_request(data='')
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')
    assert rsp_headers['Content-Language'] == 'en-US'

    data = json.loads(response)
    assert code == HTTPStatus.BAD_REQUEST
    assert 'Location' not in rsp_headers
    assert data['code'] == 'MissingParameterValue'

    req = mock_api_request(data=req_body_0)
    rsp_headers, code, response = execute_process(api_, req, 'foo')

    data = json.loads(response)
    assert code == HTTPStatus.NOT_FOUND
    assert 'Location' not in rsp_headers
    assert data['code'] == 'NoSuchProcess'

    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    data = json.loads(response)
    assert code == HTTPStatus.OK
    assert 'Location' in rsp_headers

    assert len(data.keys()) == 2
    assert data['id'] == 'echo'
    assert data['value'] == 'Hello Test!'

    cleanup_jobs.add(tuple(['hello-world',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_1)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    data = json.loads(response)
    assert code == HTTPStatus.OK
    assert 'Location' in rsp_headers

    assert len(data.keys()) == 1
    assert data['outputs'][0]['id'] == 'echo'
    assert data['outputs'][0]['value'] == 'Hello Test!'

    cleanup_jobs.add(tuple(['hello-world',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_2)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    data = json.loads(response)
    assert code == HTTPStatus.OK
    assert 'Location' in rsp_headers
    assert data['value'] == 'Hello Tést!'

    cleanup_jobs.add(tuple(['hello-world',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_3)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    data = json.loads(response)
    assert code == HTTPStatus.OK
    assert 'Location' in rsp_headers
    assert data['value'] == 'Hello Tést! This is a test.'

    cleanup_jobs.add(tuple(['hello-world',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_4)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    data = json.loads(response)
    assert code == HTTPStatus.BAD_REQUEST
    assert 'Location' in rsp_headers
    assert data['code'] == 'InvalidParameterValue'
    cleanup_jobs.add(tuple(['hello-world',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_5)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')
    data = json.loads(response)
    assert code == HTTPStatus.BAD_REQUEST
    assert 'Location' in rsp_headers
    assert data['code'] == 'InvalidParameterValue'
    assert data['description'].startswith('Error executing process: ')

    cleanup_jobs.add(tuple(['hello-world',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_6)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    data = json.loads(response)
    assert code == HTTPStatus.BAD_REQUEST
    assert 'Location' in rsp_headers
    assert data['code'] == 'InvalidParameterValue'
    assert data['description'].startswith('Error executing process: ')

    cleanup_jobs.add(tuple(['hello-world',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_0)
    rsp_headers, code, response = execute_process(api_, req, 'goodbye-world')

    response = json.loads(response)
    assert code == HTTPStatus.NOT_FOUND
    assert 'Location' not in rsp_headers
    assert response['code'] == 'NoSuchProcess'

    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    response = json.loads(response)
    assert code == HTTPStatus.OK

    cleanup_jobs.add(tuple(['hello-world',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_1, HTTP_Prefer='respond-async')
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    response = json.loads(response)
    assert code == HTTPStatus.CREATED

    assert 'Location' in rsp_headers
    assert isinstance(response, dict)
    assert 'jobID' in response
    assert 'type' in response
    assert 'status' in response
    assert response['type'] == 'process'
    assert response['status'] == 'accepted'

    cleanup_jobs.add(tuple(['hello-world',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_7)
    with mock.patch(
        'pygeoapi.process.manager.base.requests.post'
    ) as post_mocker:
        rsp_headers, code, response = execute_process(api_, req, 'hello-world')
    assert code == HTTPStatus.OK
    post_mocker.assert_any_call(
        req_body_7['subscriber']['inProgressUri'], json={},
        allow_redirects=False
    )
    post_mocker.assert_any_call(
        req_body_7['subscriber']['successUri'],
        json={'id': 'echo', 'value': 'Hello Test!'}, allow_redirects=False
    )
    assert post_mocker.call_count == 2

    cleanup_jobs.add(tuple(['hello-world',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_8)
    with mock.patch(
        'pygeoapi.process.manager.base.requests.post'
    ) as post_mocker:
        rsp_headers, code, response = execute_process(api_, req,
                                                      'hello-world2')
    assert code == HTTPStatus.OK
    post_mocker.assert_any_call(
        req_body_8['subscriber']['inProgressUri'], json={},
        allow_redirects=False
    )
    post_mocker.assert_any_call(
        req_body_8['subscriber']['successUri'],
        json={'id': 'echo', 'value': 'Hello Test!'}, allow_redirects=False
    )
    assert post_mocker.call_count == 2

    cleanup_jobs.add(tuple(['hello-world2',
                            rsp_headers['Location'].split('/')[-1]]))

    req = mock_api_request(data=req_body_8)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')
    response = json.loads(response)
    assert code == HTTPStatus.BAD_REQUEST

    req = mock_api_request(data=req_body_9)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    response = json.loads(response)
    assert code == HTTPStatus.OK
    assert 'outputs' in response
    assert isinstance(response['outputs'], list)

    req = mock_api_request(data=req_body_10)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    response2 = '{"id":"echo","value":"Hello Test document!"}'
    assert response == response2

    req = mock_api_request(data=req_body_11)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    response2 = '{"id":"echo","value":"Hello Test document as bytes response!"}'  # noqa
    assert response == response2

    req = mock_api_request(data=req_body_12)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    assert rsp_headers['Content-Type'] == 'text/plain'
    response2 = '{"id":"echo","value":"Hello Test document as text/plain media type!"}'  # noqa
    assert response == response2

    # Cleanup
    time.sleep(2)  # Allow time for any outstanding async jobs
    for _, job_id in cleanup_jobs:
        rsp_headers, code, response = delete_job(api_, mock_api_request(),
                                                 job_id)
        assert code == HTTPStatus.OK


def _execute_a_job(api_):
    req_body_sync = {
        'inputs': {
            'name': 'Sync Test'
        }
    }

    req = mock_api_request(data=req_body_sync)
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    data = json.loads(response)
    assert code == HTTPStatus.OK
    assert 'Location' in rsp_headers
    assert data['value'] == 'Hello Sync Test!'

    job_id = rsp_headers['Location'].split('/')[-1]
    return job_id


def test_delete_job(api_):
    rsp_headers, code, response = delete_job(api_, mock_api_request(),
                                             'does-not-exist')

    assert code == HTTPStatus.NOT_FOUND
    req_body_async = {
        'inputs': {
            'name': 'Async Test Deletion'
        }
    }
    job_id = _execute_a_job(api_)
    rsp_headers, code, response = delete_job(api_, mock_api_request(), job_id)

    data = json.loads(response)

    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == 'application/json'
    assert data['message'] == 'Job dismissed'

    rsp_headers, code, response = delete_job(api_, mock_api_request(), job_id)
    assert code == HTTPStatus.NOT_FOUND

    req = mock_api_request(data=req_body_async, HTTP_Prefer='respond-async')
    rsp_headers, code, response = execute_process(api_, req, 'hello-world')

    assert code == HTTPStatus.CREATED
    assert 'Location' in rsp_headers

    time.sleep(2)  # Allow time for async execution to complete
    job_id = rsp_headers['Location'].split('/')[-1]
    rsp_headers, code, response = delete_job(
        api_, mock_api_request({'f': 'html'}), job_id)
    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == 'application/json'

    rsp_headers, code, response = delete_job(api_, mock_api_request(), job_id)
    assert code == HTTPStatus.NOT_FOUND


def test_get_job_result(api_):
    rsp_headers, code, response = get_job_result(
        api_, mock_api_request(), 'not-exist',
    )
    assert code == HTTPStatus.NOT_FOUND

    job_id = _execute_a_job(api_)
    rsp_headers, code, response = get_job_result(
        api_, mock_api_request({'f': 'html'}), job_id)

    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == 'text/html'
    result = 'JSON.stringify({"id":"echo","value":"Hello Sync Test!"}'
    assert result in response

    # default response is json
    rsp_headers, code, response = get_job_result(
        api_, mock_api_request(), job_id
    )
    assert code == HTTPStatus.OK
    assert rsp_headers['Content-Type'] == 'application/json'
    assert json.loads(response)['value'] == 'Hello Sync Test!'


def test_get_jobs_single(api_):
    job_id = _execute_a_job(api_)
    headers, code, response = get_jobs(api_, mock_api_request(), job_id=job_id)
    assert code == HTTPStatus.OK

    job = json.loads(response)
    assert job['jobID'] == job_id
    assert job['status'] == 'successful'


def test_get_jobs_pagination(api_):
    # generate test jobs for querying
    for _ in range(11):
        _execute_a_job(api_)

    # test default pagination limit
    headers, code, response = get_jobs(api_, mock_api_request(), job_id=None)
    job_response = json.loads(response)
    assert len(job_response['jobs']) == 10
    assert job_response['numberMatched'] == 18
    assert job_response['numberReturned'] == 10
    assert next(
        link for link in job_response['links'] if link['rel'] == 'next'
    )['href'].endswith('/jobs?offset=10')

    headers, code, response = get_jobs(
        api_,
        mock_api_request({'limit': '10', 'offset': '9'}),
        job_id=None)
    job_response_offset = json.loads(response)
    # check to get 1 same job id with an offset of 9 and limit of 10
    same_job_ids = {job['jobID'] for job in job_response['jobs']}.intersection(
        {job['jobID'] for job in job_response_offset['jobs']}
    )
    assert len(same_job_ids) == 1
    assert next(
        link for link in job_response_offset['links'] if link['rel'] == 'prev'
    )['href'].endswith('/jobs?offset=0&limit=10')

    # test custom limit
    headers, code, response = get_jobs(
        api_,
        mock_api_request({'limit': '20'}),
        job_id=None)
    job_response = json.loads(response)
    # might be more than 11 due to test interaction
    assert len(job_response['jobs']) >= 10

    num_jobs = job_response['numberMatched']

    # test jobs = limit
    headers, code, response = get_jobs(
        api_, mock_api_request({'limit': num_jobs}), job_id=None)
    job_response = json.loads(response)
    # might be more than 11 due to test interaction
    assert len(job_response['jobs']) >= 10

    # test jobs = limit=1, offset=num_jobs-1
    headers, code, response = get_jobs(
        api_, mock_api_request({'limit': '1',
                                'offset': num_jobs-1}), job_id=None)
    job_response = json.loads(response)
    # might be more than 11 due to test interaction
    assert len(job_response['jobs']) == 1
    assert 'next' not in [link.get('rel') for link in job_response['links']]
