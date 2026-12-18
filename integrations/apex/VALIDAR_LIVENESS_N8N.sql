-- Create an AJAX Callback in a separate demo page. APEX 20.1 / Oracle 19c.
-- Create web credential N8N_BIOMETRIA and configure webhook authentication.
-- Read the result from n8n; do not use this demo callback to authorize real operations.
DECLARE
    l_sid VARCHAR2(100) := apex_application.g_x01;
    l_body CLOB;
    l_response CLOB;
    l_json JSON_OBJECT_T;
    l_validado BOOLEAN := FALSE;
    l_status VARCHAR2(50) := 'LOW_CONFIDENCE';
    l_reason VARCHAR2(100) := 'SERVICE_ERROR';
    c_url CONSTANT VARCHAR2(500) := 'https://TU-N8N/webhook/utpl-identity-result';
BEGIN
    IF l_sid IS NULL OR NOT REGEXP_LIKE(l_sid, '^[A-Za-z0-9_-]{32}$') THEN
        RAISE_APPLICATION_ERROR(-20001, 'SESSION_INVALID');
    END IF;
    l_json := JSON_OBJECT_T();
    l_json.put('sessionId', l_sid);
    l_body := l_json.to_clob;
    apex_web_service.g_request_headers.DELETE;
    apex_web_service.g_request_headers(1).name := 'Content-Type';
    apex_web_service.g_request_headers(1).value := 'application/json';
    l_response := apex_web_service.make_rest_request(
        p_url => c_url,
        p_http_method => 'POST',
        p_body => l_body,
        p_transfer_timeout => 15,
        p_credential_static_id => 'N8N_BIOMETRIA'
    );
    IF apex_web_service.g_status_code NOT BETWEEN 200 AND 299 THEN
        RAISE_APPLICATION_ERROR(-20002, 'SERVICE_ERROR');
    END IF;
    l_json := JSON_OBJECT_T.parse(l_response);
    IF l_json.has('status') THEN l_status := l_json.get_string('status'); END IF;
    IF l_json.has('reason_code') THEN l_reason := l_json.get_string('reason_code'); END IF;
    IF l_json.has('solicitudId')
       AND l_json.get_string('solicitudId') = l_sid
       AND l_status = 'MATCH'
       AND l_json.has('assurance_level')
       AND l_json.get_string('assurance_level') = 'SIMULATOR_BASIC'
       AND l_json.has('validado') THEN
        l_validado := l_json.get_boolean('validado');
    END IF;
    apex_json.open_object;
    apex_json.write('validado', l_validado);
    apex_json.write('status', l_status);
    apex_json.write('reason_code', l_reason);
    IF l_json.has('similarity_score') AND NOT l_json.get('similarity_score').is_null THEN
        apex_json.write('similarity_score', l_json.get_number('similarity_score'));
    END IF;
    apex_json.write('assurance_level', 'SIMULATOR_BASIC');
    apex_json.close_object;
    IF DBMS_LOB.ISTEMPORARY(l_body) = 1 THEN DBMS_LOB.FREETEMPORARY(l_body); END IF;
    IF DBMS_LOB.ISTEMPORARY(l_response) = 1 THEN DBMS_LOB.FREETEMPORARY(l_response); END IF;
EXCEPTION WHEN OTHERS THEN
    IF DBMS_LOB.ISTEMPORARY(l_body) = 1 THEN DBMS_LOB.FREETEMPORARY(l_body); END IF;
    IF DBMS_LOB.ISTEMPORARY(l_response) = 1 THEN DBMS_LOB.FREETEMPORARY(l_response); END IF;
    apex_json.open_object;
    apex_json.write('validado', FALSE);
    apex_json.write('reason_code', 'SERVICE_ERROR');
    apex_json.close_object;
END;
