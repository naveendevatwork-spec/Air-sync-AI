package com.airsync.legacy;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.*;
import org.w3c.dom.Document;

import javax.xml.parsers.DocumentBuilderFactory;
import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

@SpringBootApplication
@RestController
public class LegacySoapReservationApplication {

    private final Map<String, String> idempotentConfirmations = new ConcurrentHashMap<>();

    public static void main(String[] args) {
        SpringApplication.run(LegacySoapReservationApplication.class, args);
    }

    @GetMapping("/health")
    public Map<String, String> health() {
        return Map.of("status", "UP", "service", "java-legacy-soap-reservation");
    }

    @PostMapping(value = "/ws/reservations", consumes = {MediaType.TEXT_XML_VALUE, MediaType.APPLICATION_XML_VALUE}, produces = MediaType.TEXT_XML_VALUE)
    public String handleSoapRebook(@RequestBody String soapXml) throws Exception {
        DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
        factory.setNamespaceAware(true);
        Document doc = factory.newDocumentBuilder()
                .parse(new ByteArrayInputStream(soapXml.getBytes(StandardCharsets.UTF_8)));

        String pnr = textOf(doc, "Pnr");
        String locator = textOf(doc, "LegacyRecordLocator");
        String toFlight = textOf(doc, "ToFlightNumber");
        String seat = textOf(doc, "SeatNumber");
        String idemKey = textOf(doc, "IdempotencyKey");
        String conf = idempotentConfirmations.computeIfAbsent(
                idemKey.isEmpty() ? UUID.randomUUID().toString() : idemKey,
                k -> "JAVA-" + UUID.randomUUID().toString().substring(0, 8).toUpperCase()
        );

        return """
                <?xml version="1.0" encoding="UTF-8"?>
                <soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:res="http://airsync.com/legacy/reservation">
                  <soapenv:Body>
                    <res:RebookReservationResponse>
                      <res:Status>CONFIRMED</res:Status>
                      <res:ConfirmationCode>%s</res:ConfirmationCode>
                      <res:LegacyRecordLocator>%s</res:LegacyRecordLocator>
                      <res:SyncedFlight>%s</res:SyncedFlight>
                      <res:SyncedSeat>%s</res:SyncedSeat>
                      <res:Message>Committed to Java Legacy Reservation Core (PNR %s)</res:Message>
                    </res:RebookReservationResponse>
                  </soapenv:Body>
                </soapenv:Envelope>
                """.formatted(conf, locator, toFlight, seat, pnr);
    }

    private String textOf(Document doc, String localName) {
        var list = doc.getElementsByTagNameNS("*", localName);
        if (list.getLength() == 0) {
            list = doc.getElementsByTagName(localName);
        }
        return list.getLength() > 0 ? list.item(0).getTextContent().trim() : "";
    }
}
