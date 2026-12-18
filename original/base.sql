DECLARE
    l_payload    CLOB;
    l_respuesta  CLOB;
    l_json       JSON_OBJECT_T;
    l_elemento   JSON_ELEMENT_T;
    l_validado   BOOLEAN := FALSE;
    c_url CONSTANT VARCHAR2(500) :=
        'https://TU-N8N/webhook/validacion-facial';

    PROCEDURE liberar_recursos IS
    BEGIN
        IF DBMS_LOB.ISTEMPORARY(l_payload) = 1 THEN
            DBMS_LOB.FREETEMPORARY(l_payload);
        END IF;
        IF DBMS_LOB.ISTEMPORARY(l_respuesta) = 1 THEN
            DBMS_LOB.FREETEMPORARY(l_respuesta);
        END IF;
    END liberar_recursos;
BEGIN
    DBMS_LOB.CREATETEMPORARY(
        l_payload,
        TRUE
    );
    IF apex_application.g_f01.COUNT = 0 THEN
        RAISE_APPLICATION_ERROR(
            -20001,
            'No se recibieron evidencias'
        );
    END IF;
    FOR i IN 1 .. apex_application.g_f01.COUNT LOOP
        DBMS_LOB.WRITEAPPEND(
            l_payload,
            LENGTH(apex_application.g_f01(i)),
            apex_application.g_f01(i)
        );
        IF DBMS_LOB.GETLENGTH(l_payload) > 15000000 THEN
            RAISE_APPLICATION_ERROR(
                -20002,
                'La solicitud excede el tamaño permitido'
            );
        END IF;
    END LOOP;
    -- Verificar estructura JSON.
    l_json := JSON_OBJECT_T.PARSE(l_payload);
    -- Configurar cabeceras.
    apex_web_service.g_request_headers.DELETE;
    apex_web_service.g_request_headers(1).name := 'Content-Type';
    apex_web_service.g_request_headers(1).value := 'application/json';

    -- Enviar información a n8n.
    l_respuesta :=
        apex_web_service.make_rest_request(

            p_url                  => c_url,

            p_http_method          => 'POST',

            p_body                 => l_payload,

            p_transfer_timeout     => 60,

            p_credential_static_id => 'N8N_BIOMETRIA'

        );

    -- Procesar respuesta.
    IF apex_web_service.g_status_code
        BETWEEN 200 AND 299
    THEN
        l_elemento := JSON_ELEMENT_T.PARSE(l_respuesta);

        IF l_elemento.is_object THEN
            l_json := TREAT(l_elemento AS JSON_OBJECT_T);
            IF l_json.has('validado') THEN
                IF l_json.get('validado').is_boolean THEN
                    l_validado := l_json.get_boolean('validado');
                END IF;
            END IF;
        ELSIF l_elemento.is_boolean THEN
            l_validado := l_elemento.to_string = 'true';
        END IF;
    END IF;
    
    liberar_recursos;
    apex_json.open_object;
    IF l_validado THEN
        apex_json.write('validado', TRUE);
    ELSE
        apex_json.write('validado', FALSE);
    END IF;
    apex_json.close_object;

EXCEPTION
    WHEN OTHERS THEN
        liberar_recursos;
        apex_debug.error(
            'VALIDAR_LIVENESS_N8N: %s',
            SQLERRM
        );
        apex_json.open_object;
        apex_json.write('validado', FALSE);
        apex_json.write('motivo', 'ERROR_SERVICIO');
        apex_json.close_object;
END;
 